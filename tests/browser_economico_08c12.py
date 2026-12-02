"""08C.12: servidor loopback y navegador sobre histórico derivado en modo ro."""
import csv,hashlib,io,json,os,sys,tempfile,threading,time,types,uuid
from pathlib import Path
from unittest.mock import Mock
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
path=ROOT/'data/integracion_08c10_v3.db'; operating=ROOT/'data/samee100.db'
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
before=[sha(path),sha(operating)]; os.environ['SAMEE_DB_PATH']=str(path)
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=Mock()); sys.modules['util']=types.ModuleType('util')
import api.app as app
from db.samee100_db import _db_selection
assert _db_selection()==(path.resolve(),True)
server=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
try:
 with tempfile.TemporaryDirectory(prefix='samee_economico_') as td, sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    page=browser.new_page(viewport={'width':1366,'height':900},accept_downloads=True)
    errors=[]; console_errors=[]; page.on('pageerror',lambda error:errors.append(str(error))); page.on('console',lambda message:console_errors.append(message.text) if message.type=='error' else None)
    page.on('response',lambda r:print('HTTP_ERROR',r.status,r.request.method,r.url,'body',r.text()[:180],flush=True) if r.status>=400 else None)
    page.on('requestfailed',lambda r:print('REQUEST_FAILED',r.method,r.url,r.failure,flush=True))
    page.on('console',lambda m:print('CONSOLE_ERROR',m.text,'LOCATION',m.location,flush=True) if m.type=='error' else None)
    base=f'http://127.0.0.1:{server.server_port}'; page.goto(base+'/dashboard',wait_until='load')
    assert page.locator('#solarTarifa').input_value()=='863,61'
    def query(start,end):
        page.locator('#fechaInicioReporte').fill(start); page.locator('#fechaFinReporte').fill(end)
        t=time.perf_counter()
        with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url,timeout=60000) as response:
            page.locator('#solarFiltro button[type=submit]').click()
        r=response.value; body=r.body(); assert r.status==200
        page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')",timeout=60000)
        print('HTTP',r.status,round(time.perf_counter()-t,3),len(body),r.url,flush=True)
        return json.loads(body)
    legacy=page.request.get(base+'/api/solar/exportar?inicio=1789051920&fin=1789055220&formato=csv')
    assert legacy.status==200
    legacyrows=list(csv.reader(io.StringIO(legacy.body().decode('utf-8-sig'))))
    assert len(legacyrows)==60 and len(legacyrows[0])==13
    print('LEGACY_EXPORT',len(legacyrows),'filas',len(legacyrows[0]),'columnas',flush=True)
    data=query('2026-09-10T09:52','2026-09-10T10:47')
    assert [data['dispositivos'][d]['exportacion_periodo']['kwh'] for d in ('29','30')]==[3.584,2.096]
    assert data['economico']['total']['valor_cop']==4905.3
    assert page.locator('#solarV29').inner_text()=='COP 3.095,18'
    assert page.locator('#solarV30').inner_text()=='COP 1.810,13'
    assert page.locator('#solarVT').inner_text()=='COP 4.905,30'
    assert page.evaluate("Chart.getChart('solarEconomic').data.datasets.length")==3
    api_requests=[]; page.on('request',lambda r:api_requests.append(r.url) if '/api/solar/consolidado?' in r.url else None)
    page.locator('#solarTarifa').fill('1.000,00'); assert page.locator('#solarVT').inner_text()=='COP 5.680,00'
    assert not api_requests
    for button in ('solarCsv','solarExcel'):
        with page.expect_download(timeout=60000) as pending: page.locator('#'+button).click()
        target=Path(td)/pending.value.suggested_filename; pending.value.save_as(target)
        if button=='solarCsv': csvrows=list(csv.reader(io.StringIO(target.read_text(encoding='utf-8-sig'))))
        else:
            book=load_workbook(target,read_only=False,data_only=True); ws=book.active
            xlsxrows=list(ws.values); assert ws['P2'].data_type=='n' and 'COP' in ws['P2'].number_format; book.close()
    assert len(csvrows)==len(xlsxrows)==60 and len(csvrows[0])==18
    for left,right in zip(csvrows,xlsxrows):
        for a,b in zip(left,right):
            if b is None: assert a==''
            elif isinstance(b,bool): assert a==str(b)
            elif isinstance(b,(float,int)): assert float(a)==float(b)
            else: assert a==str(b),(a,b)
    print('EXPORT_ROWS',len(csvrows),'COLS',len(csvrows[0]),'CELLS',len(csvrows)*len(csvrows[0]),'DIFFERENCES',0,flush=True)
    page.wait_for_function("document.querySelectorAll('#listaVariablesReporte input').length > 0",timeout=30000)
    page.reload(wait_until='load'); assert page.locator('#solarTarifa').input_value()=='1000,00'
    page.locator('#solarTarifaRestablecer').click(); assert page.locator('#solarTarifa').input_value()=='863,61'
    query('2026-09-10T09:52','2026-09-10T10:47')
    for width in (320,360,375,390,768,1366,1920):
        page.set_viewport_size({'width':width,'height':900}); page.wait_for_timeout(300)
        v=page.evaluate('''() => ({width:innerWidth,client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})''')
        assert v['client']==v['scroll'],v
        print('VIEWPORT',json.dumps(v),flush=True)
    page.set_viewport_size({'width':1366,'height':900}); page.wait_for_timeout(300)
    page.wait_for_function("document.querySelectorAll('#listaVariablesReporte input').length > 0",timeout=30000)
    run_id=uuid.uuid4().hex
    for name, image in (('economico', page.locator('.solar-panel').screenshot()), ('dashboard_completo', page.screenshot(full_page=True))):
        evidence=ROOT/'docs/bitacora'/f'08c12c_{run_id}_{name}.png'
        with evidence.open('xb') as output: output.write(image)
        print('EVIDENCIA',evidence,flush=True)
    page.locator('#solarTarifa').fill('-1'); assert page.locator('#solarCsv').is_disabled()
    page.locator('#solarTarifaRestablecer').click()
    query('2026-09-01T09:00','2026-09-01T10:00')
    assert page.locator('#solarVT').inner_text()=='Sin datos'
    assert not errors,errors
    print('PAGE_ERRORS',json.dumps(errors),'CONSOLE_ERRORS',json.dumps(console_errors),'HISTORICAL_PASS',flush=True)
    browser.close()
finally:
 server.shutdown()
 print('HASH_BEFORE',*before,flush=True); after=[sha(path),sha(operating)]; print('HASH_AFTER',*after,flush=True); assert before==after
