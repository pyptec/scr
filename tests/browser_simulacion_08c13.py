"""08C.13: escenarios sintéticos aislados, API real y navegador local."""
import csv, hashlib, io, json, os, sqlite3, sys, threading, time, types, uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
paths=[ROOT/'data/integracion_08c10_v3.db',ROOT/'data/samee100.db']
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
before=[sha(p) for p in paths]; os.environ['SAMEE_DB_PATH']=str(paths[0])
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=Mock()); sys.modules['util']=types.ModuleType('util')
import api.app as app
from flask import request
original_get_conn=app.get_conn
scenario={'name':'normal'}
end=int(time.time()//60)*60; start=end-1800

def synthetic():
 db=sqlite3.connect(':memory:'); db.row_factory=sqlite3.Row
 db.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(29,10),(30,10);")
 name=scenario['name']
 energies={'normal':(3,2),'incompleto':(3,2),'cero':(0,0),'extremo':(0,2),'ausente':(None,2),'fuera':(100000000000,0),'actual':(3,2),'antigua':(3,2),'mixta':(3,2)}[name]
 rows=[]
 for idx,d in enumerate((29,30)):
  value=energies[idx]
  if value is not None:
   times=[start,start+600,start+1200,end]
   if name=='incompleto' and d==29: times=[start,end]
   for t in times: rows.append((str(t),100+value*(t-start)/1800,str(d),104))
  times_power=[(start+300,4+idx)] if name=='antigua' or (name=='mixta' and d==29) else [(start+300,4+idx),(start+900,5+idx),(end-60,6+idx)]
  for t,power in times_power: rows.append((str(t),power,str(d),61))
 db.executemany("INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES(?,?,?,'device',?)",rows)
 return db

def get_conn():
 return synthetic() if request.path.startswith('/api/solar/') else original_get_conn()
app.get_conn=get_conn
server=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_port}'
local=lambda t:datetime.fromtimestamp(t,timezone(timedelta(hours=-5))).strftime('%Y-%m-%dT%H:%M')
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
  page=browser.new_page(viewport={'width':1366,'height':900},accept_downloads=True)
  errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
  mocked=[]
  def isolate(route):
   url=route.request.url
   if '/api/solar/' in url: route.continue_(); return
   mocked.append(url.split('?',1)[0].rsplit('/',1)[-1])
   body={'serie':[],'series':{},'datos':[],'variables':[]} if '/api/variables' not in url else []
   route.fulfill(status=200,content_type='application/json',body=json.dumps(body))
  page.route('**/api/**',isolate)
  page.goto(base+'/dashboard',wait_until='load')
  page.evaluate("""() => {let b=document.createElement('div');b.id='simulationLabel';b.textContent='SIMULACIÓN — LABORATORIO · SOLAR; OTRAS VISTAS SIN DATOS';b.style.cssText='background:#ffe28b;color:#222;font:bold 20px sans-serif;text-align:center;padding:12px';document.body.prepend(b)}""")
  page.locator('#fechaInicioReporte').fill(local(start)); page.locator('#fechaFinReporte').fill(local(end)); page.locator('#solarTarifa').fill('1')
  run=uuid.uuid4().hex
  tabs=['resumen','detalle','economico','calidad','reportes']
  solar_requests=[]; page.on('request',lambda r: solar_requests.append(r.url) if '/api/solar/' in r.url else None)
  page.evaluate("window.__navigationMarker='unchanged'")
  for name in ('normal','incompleto','extremo','cero','ausente','fuera','actual','antigua','mixta'):
   scenario['name']=name
   with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url,timeout=60000) as pending: page.locator('#solarFiltro button[type=submit]').click()
   response=pending.value; assert response.status==200; data=response.json()
   page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')")
   assert data['inicio_utc']==start and data['fin_utc']==end
   shares=data['participacion_porcentaje']
   page.locator('#tab-resumen').click(); page.wait_for_timeout(100)
   has_pie=page.evaluate("Boolean(Chart.getChart('solarPie'))")
   has_economic=page.evaluate("Boolean(Chart.getChart('participacionEconomica'))")
   assert has_pie == (shares['29'] is not None),(name,has_pie,shares)
   assert has_economic == (shares['29'] is not None and name!='fuera'),(name,has_economic)
   assert 'NaN' not in page.locator('#solarParticipation').inner_text()
   if name=='normal':
    count_before=len(solar_requests)
    for tab in tabs: page.locator('#tab-'+tab).click()
    page.wait_for_timeout(300); count_after=len(solar_requests)
    assert count_before==count_after and page.evaluate("window.__navigationMarker")=='unchanged'
    assert page.locator('#fechaInicioReporte').input_value()==local(start) and page.locator('#solarTarifa').input_value()=='1'
    assert page.locator('#vista-detalle .tabla-valores').count()==1 and page.locator('#vista-reportes #tablaUltimos').count()==1
    print('NAV_SOLAR_HTTP_BEFORE',count_before,'AFTER',count_after,'PASS',flush=True)
    for width in (320,360,375,390,768,1366,1920):
     page.set_viewport_size({'width':width,'height':900})
     for tab in tabs:
      page.locator('#tab-'+tab).click(); assert page.evaluate('document.documentElement.clientWidth===document.documentElement.scrollWidth'),(width,tab)
      if width in (320,360,375,390,768,1366,1920):
       page.wait_for_timeout(80)
       mobile=ROOT/'docs/bitacora'/f'08c13_mobile_{run}_{width}_{tab}.png'
       with mobile.open('xb') as f: f.write(page.screenshot(full_page=True))
     print('VIEWPORT',width,'PASS',flush=True)
    page.set_viewport_size({'width':1366,'height':900})
   if name in ('normal','actual','antigua','mixta'): assert shares['29']==60 and shares['30']==40,shares
   if name=='extremo': assert shares['29']==0 and shares['30']==100,shares
   if name in ('cero','ausente','incompleto'): assert shares['29'] is None and shares['30'] is None,(name,shares)
   if name=='incompleto': assert data['dispositivos']['29']['exportacion_periodo']['quality']=='laguna' and data['exportacion_total_kwh']['quality']=='parcial'
   if name=='fuera': assert data['economico']['total']['estado']=='fuera_de_rango'
   if name=='actual': assert data['potencia_total_kw']['valor']==13 and page.locator('[data-copy=solarPT]').first.inner_text()=='13 kW'
   if name=='antigua': assert data['potencia_total_kw']['valor'] is None and page.locator('[data-copy=solarPT]').first.inner_text()=='Sin datos'
   if name=='mixta': assert data['dispositivos']['29']['potencia_kw'] is None and data['dispositivos']['30']['potencia_kw']==7 and data['potencia_total_kw']['quality']=='parcial'
   for econ in (0,1):
    results=[]
    for fmt in ('csv','xlsx'):
     res=page.request.get(base+f'/api/solar/exportar?inicio={start}&fin={end}&economico={econ}&tarifa_cop_kwh=1&formato={fmt}'); assert res.status==200
     if fmt=='csv': results.append(list(csv.reader(io.StringIO(res.body().decode('utf-8-sig')))))
     else:
      wb=load_workbook(io.BytesIO(res.body()),data_only=True); results.append(list(wb.active.values)); wb.close()
    page.locator('#tab-reportes').click()
    buttons=(('descargarEnergiaCsv','csv'),('descargarEnergiaExcel','xlsx')) if econ==0 else (('descargarEconomicoCsv','csv'),('descargarEconomicoExcel','xlsx'))
    for button,fmt in buttons:
     with page.expect_download(timeout=60000) as dl: page.locator('#'+button).click()
     raw=Path(dl.value.path()).read_bytes()
     if fmt=='csv': downloaded=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
     else:
      book=load_workbook(io.BytesIO(raw),data_only=True); downloaded=list(book.active.values); book.close()
     assert downloaded==results[0 if fmt=='csv' else 1],(name,button)
    print('BOTONES',econ,name,'PASS',flush=True)
    assert len(results[0])==len(results[1])
    for left,right in zip(*results):
     for a,b in zip(left,right):
      if b is None: assert a==''
      elif isinstance(b,bool): assert a==str(b)
      elif isinstance(b,(float,int)): assert float(a)==float(b)
      else: assert a==str(b)
    row=next(r for r in results[1][1:] if r[4]=='29' and r[5]=='exportacion_periodo')
    assert row[6]==data['dispositivos']['29']['exportacion_periodo']['kwh'] and row[8]==data['dispositivos']['29']['exportacion_periodo']['quality']
   print('SCENARIO',name,'shares',shares,'energy',data['exportacion_total_kwh'],'EXPORT_CSV_XLSX_PASS',flush=True)
   if name in ('normal','incompleto','extremo','actual','ausente','fuera','antigua','mixta'):
    page.evaluate("name => document.getElementById('simulationLabel').textContent='SIMULACIÓN — LABORATORIO · SOLAR; OTRAS VISTAS SIN DATOS · '+name",name)
    for tab in tabs:
     page.locator('#tab-'+tab).click(); page.wait_for_timeout(120)
     out=ROOT/'docs/bitacora'/f'08c13_sim_{run}_{name}_{tab}.png'
     with out.open('xb') as f: f.write(page.screenshot(full_page=True))
     print('EVIDENCIA',out.name,flush=True)
  print('MOCKED_ENDPOINTS',sorted(set(mocked)),flush=True)
  assert not errors,errors
  print('PAGE_ERRORS',json.dumps(errors),'SIMULATION_PASS',flush=True)
  browser.close()
finally:
 server.shutdown(); after=[sha(p) for p in paths]
 print('HASH_BEFORE',*before,flush=True); print('HASH_AFTER',*after,flush=True); assert before==after
