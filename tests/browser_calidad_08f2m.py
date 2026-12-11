"""Revisión de Calidad con API real y base temporal exclusivamente sintética."""
import os, sqlite3, sys, tempfile, threading, uuid, types
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with tempfile.TemporaryDirectory(prefix='samee_08f2m_') as folder:
    path = Path(folder) / 'synthetic.db'
    db = sqlite3.connect(path)
    db.executescript((ROOT / 'db/schema.sql').read_text(encoding='utf-8'))
    db.execute('CREATE TABLE samee_demo_metadata(marker TEXT)')
    db.execute("INSERT INTO samee_demo_metadata VALUES('SAMEE200_SIMULACION_08C14')")
    db.executemany('INSERT INTO dispositivos(device_id,gateway_id,nombre) VALUES(?,17,?)', [(60,'ME337-1 SIMULADO'),(61,'ME337-2 SIMULADO')])
    start = int(datetime(2026,12,7,18,45,tzinfo=timezone.utc).timestamp())
    for device in (60,61):
        for n in range(5):
            for unit, value in ((61,7+n),(100,40+n),(104,0)):
                db.execute('INSERT INTO mediciones_detalle(timestamp_utc,device_id,gateway_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?,?)', (str(start+n*600),str(device),17,'device',unit,value,'synthetic'))
    db.commit(); db.close()
    os.environ['SAMEE_DB_PATH'] = os.environ['SAMEE_DEMO_DB'] = str(path)
    sys.modules['dotenv'] = types.SimpleNamespace(load_dotenv=lambda *args, **kwargs: None)
    import api.app as module
    module._solar_branches = lambda: {d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
    server = make_server('127.0.0.1',0,module.app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
            page=browser.new_page(viewport={'width':1366,'height':900})
            errors=[]
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/dashboard/calidad',wait_until='load')
            page.locator('#fechaInicioReporte').fill('2026-12-07T13:45')
            page.locator('#fechaFinReporte').fill('2026-12-07T14:26')
            with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url and r.status==200,timeout=30000):
                page.locator('#solarFiltro').evaluate('el => el.requestSubmit()')
            page.wait_for_function("document.querySelector('#solarEstado').textContent.includes('Consulta cargada')")
            assert 'tiempo solicitado' in page.locator('#diagnosticoCobertura').inner_text()
            assert 'Cobertura de adquisición no verificada' in page.locator('#vista-calidad').inner_text()
            assert 'Comunicación Modbus actual: no verificada' in page.locator('#vista-calidad').inner_text()
            assert page.locator('#diagnosticoProgreso').is_visible()
            assert 0 < float(page.locator('#diagnosticoProgreso').get_attribute('value')) <= 100
            assert 'Escala de potencia pendiente' in page.locator('#diagnosticoHallazgos').inner_text()
            page.locator('#vista-calidad details').first.evaluate('(el) => el.open = true')
            page.locator('#vista-calidad .calidad-avanzada details').nth(2).evaluate('(el) => el.open = true')
            assert 'Escala de potencia pendiente de validación' in page.locator('#vista-calidad').inner_text()
            run=uuid.uuid4().hex[:10]
            for width in (320,375,390,768,1366):
                page.set_viewport_size({'width':width,'height':900})
                page.wait_for_timeout(150)
                dims=page.evaluate('''() => ({client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})''')
                assert dims['client']==dims['scroll'], (width,dims)
                out=ROOT/'docs/bitacora'/f'08f2o_{run}_{width}.png'
                page.screenshot(path=str(out),full_page=True)
                print('VISUAL_SINTETICO',width,'PASS',out.name,flush=True)
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
