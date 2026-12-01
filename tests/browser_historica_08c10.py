"""Navegador aislado para la copia histórica ya derivada; requiere Playwright y Chrome."""
import csv, io, json, sqlite3, sys, tempfile, threading, types
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
path=Path(sys.argv[1]).resolve(); assert path.is_file()
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=Mock())
with patch('db.samee100_db.init_db'): import api.app as app
def get_conn():
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True); c.row_factory=sqlite3.Row; return c
app.get_conn=get_conn
server=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
start,end=1789051920,1789055220
local=lambda t:datetime.fromtimestamp(t,timezone(timedelta(hours=-5))).strftime('%Y-%m-%dT%H:%M')
try:
 with tempfile.TemporaryDirectory(prefix='samee_hist_browser_') as td, sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    page=browser.new_page(viewport={'width':1366,'height':900},accept_downloads=True)
    page.goto(f'http://127.0.0.1:{server.server_port}/dashboard',wait_until='load')
    page.locator('#fechaInicioReporte').fill(local(start)); page.locator('#fechaFinReporte').fill(local(end))
    with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url,timeout=60000) as pending:
        page.locator('#solarFiltro button[type=submit]').click()
    response=pending.value; assert response.status==200; data=response.json()
    assert data['inicio_utc']==start and data['fin_utc']==end
    page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')",timeout=60000)
    assert page.locator('#solarParticipation').inner_text().find('%')>=0
    assert all(page.locator('#'+i).count()==1 for i in ('solarP29','solarP30','solarPT','solarE29','solarE30','solarET','solarPower','solarEnergy','solarPie'))
    for i,d in (('solarE29','29'),('solarE30','30')):
        assert str(data['dispositivos'][d]['exportacion_periodo']['kwh']).replace('.',',') in page.locator('#'+i).inner_text()
    charts=page.evaluate("() => Object.fromEntries(['solarPower','solarEnergy','solarPie'].map(id=>[id,Chart.getChart(id)?.data.datasets.map(d=>d.data.length)]))")
    assert charts['solarPower'] and len(charts['solarPower'])==3 and charts['solarEnergy'] and len(charts['solarEnergy'])==3 and charts['solarPie']==[2]
    print('CHARTS',json.dumps(charts),flush=True)
    page.locator('.solar-panel').screenshot(path=str(ROOT/'docs/bitacora/08c10_historica_dashboard.png'))
    for width in (320,360,375,390,768,1366):
        page.set_viewport_size({'width':width,'height':900})
        page.wait_for_timeout(300)
        info=page.evaluate('''() => ({width:innerWidth,client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,canvases:[...document.querySelectorAll('#solarPower,#solarEnergy,#solarPie')].map(x=>({width:x.width,height:x.height}))})''')
        assert info['client']==info['scroll'] and all(c['width']>0 and c['height']>0 for c in info['canvases'])
        print('VIEWPORT',json.dumps(info),flush=True)
    for button in ('solarCsv','solarExcel'):
        with page.expect_download(timeout=60000) as pending: page.locator('#'+button).click()
        download=pending.value; target=Path(td)/download.suggested_filename; download.save_as(target)
        if button=='solarCsv': rows=list(csv.reader(io.StringIO(target.read_text(encoding='utf-8-sig'))))
        else:
            wb=load_workbook(target,read_only=True,data_only=True); rows=list(wb.active.values); wb.close()
        assert all(str(row[0])==str(start) and str(row[1])==str(end) for row in rows[1:])
        print('DOWNLOAD',button,'bytes',target.stat().st_size,'rows',len(rows),flush=True)
    print('BROWSER',json.dumps({'start':start,'end':end,'cards':{i:page.locator('#'+i).inner_text() for i in ('solarP29','solarP30','solarPT','solarE29','solarE30','solarET')},'pie':page.locator('#solarParticipation').inner_text(),'status':page.locator('#solarEstado').inner_text()},ensure_ascii=False),flush=True)
    browser.close()
finally: server.shutdown()
