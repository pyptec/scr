"""Prueba visual y de rendimiento local, exclusivamente con datos sintéticos."""
import csv
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.modules['dotenv'] = types.SimpleNamespace(load_dotenv=lambda *a, **k: None)
import db.samee100_db as database
database.init_db = lambda: None
import api.app as module
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server


def run():
    with tempfile.TemporaryDirectory(prefix='samee_solar_test_') as td:
        path = Path(td) / 'synthetic.db'
        db = sqlite3.connect(path)
        db.executescript((ROOT / 'db/schema.sql').read_text(encoding='utf-8'))
        db.execute("INSERT INTO gateways(gateway_id,nombre) VALUES(10,'Sintetico')")
        db.executemany('INSERT INTO dispositivos(device_id,gateway_id,nombre) VALUES(?,10,?)', [(29,'ME337-1'),(30,'ME337-2')])
        db.executemany('INSERT INTO unidades(unit_id,name,simbol) VALUES(?,?,?)', [(61,'Potencia','kW'),(104,'Exportacion','kWh')])
        end = int(time.time()) // 600 * 600 - 600
        start = end - 365 * 86400
        rows = ((str(t), str(d), 'device', unit, (d-27)*2 + (n % 100)/10 if unit==61 else n*(d-28), 'test')
                for d in (29,30) for n,t in enumerate(range(start,end+601,600)) for unit in (61,104))
        db.executemany('INSERT INTO mediciones_detalle(timestamp_utc,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?)', rows)
        db.commit(); db.close()
        def get_conn():
            c=sqlite3.connect(path); c.row_factory=sqlite3.Row; return c
        module.get_conn=get_conn
        server=make_server('127.0.0.1',0,module.app,threaded=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        output=ROOT/'docs/bitacora'
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
                page=browser.new_page(viewport={'width':320,'height':900},device_scale_factor=1)
                page.goto(base+'/dashboard',wait_until='load')
                for width in (320,360,375,390,768,1366):
                    page.set_viewport_size({'width':width,'height':900})
                    page.wait_for_timeout(200)
                    info=page.evaluate('''() => ({width:innerWidth, client:document.documentElement.clientWidth, scroll:document.documentElement.scrollWidth,
                       overflowing:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1 && !e.closest('.tabla-box')).slice(0,12).map(e=>({tag:e.tagName,id:e.id,cls:e.className,right:Math.round(e.getBoundingClientRect().right)}))})''')
                    print('VIEWPORT',json.dumps(info,ensure_ascii=False),flush=True)
                    page.screenshot(path=str(output/f'08c07_{width}.png'),full_page=True)
                    if '--audit' not in sys.argv:
                        assert info['scroll'] == info['client'], f'desbordamiento {info}'
                if '--audit' in sys.argv:
                    browser.close(); return
                local=lambda ts:datetime.fromtimestamp(ts,timezone(timedelta(hours=-5))).strftime('%Y-%m-%dT%H:%M')
                page.set_viewport_size({'width':1366,'height':900})
                for label,seconds in [('hora',3600),('dia',86400),('semana',7*86400),('mes',30*86400),('anio',365*86400)]:
                    page.locator('#fechaInicioReporte').fill(local(end-seconds))
                    page.locator('#fechaFinReporte').fill(local(end))
                    t0=time.perf_counter()
                    with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url, timeout=120000) as response_info:
                        page.locator('#solarFiltro button[type=submit]').click()
                    response=response_info.value
                    body=response.body(); payload=json.loads(body)
                    page.wait_for_function("document.querySelector('#solarEstado').textContent.startsWith('Consulta cargada')",timeout=120000)
                    elapsed=time.perf_counter()-t0
                    stats={'rango':label,'bytes':len(body),'http_ms':response.request.timing.get('responseEnd'),
                           'total_ms':round(elapsed*1000,1),'render_ms':page.locator('#solarEstado').get_attribute('data-render-ms'),
                           'process_ms':page.locator('#solarEstado').get_attribute('data-process-ms'),
                           'power_points':len(payload['potencia_total_serie_kw']),'energy_points':len(payload['exportacion_serie_kwh']),
                           'energia':payload['exportacion_total_kwh']['valor'],'ui':page.locator('#solarET').inner_text()}
                    assert page.locator('#solarEstado').inner_text().startswith('Consulta cargada')
                    def ui_value(value, unit):
                        return page.evaluate("v => v === null ? 'Sin datos' : Number(v).toLocaleString('es-CO', {maximumFractionDigits:3})", value) + ('' if value is None else ' '+unit)
                    for device in ('29','30'):
                        meter=payload['dispositivos'][device]
                        assert page.locator('#solarP'+device).inner_text() == ui_value(meter['potencia_kw'],'kW')
                        assert page.locator('#solarE'+device).inner_text() == ui_value(meter['exportacion_periodo']['kwh'],'kWh')
                        assert meter['exportacion_periodo']['quality'] in page.locator('#solarEQ'+device).inner_text()
                    assert page.locator('#solarPT').inner_text() == ui_value(payload['potencia_total_kw']['valor'],'kW')
                    assert page.locator('#solarET').inner_text() == ui_value(payload['exportacion_total_kwh']['valor'],'kWh')
                    assert page.locator('#solarParticipation').inner_text().find('ME337-1') >= 0
                    assert page.evaluate("['solarPower','solarEnergy','solarPie'].every(id=>!!Chart.getChart(id))")
                    print('BENCH',json.dumps(stats,ensure_ascii=False),flush=True)
                for width in (320,360,375,390,768,1366):
                    page.set_viewport_size({'width':width,'height':900})
                    page.wait_for_timeout(200)
                    layout=page.evaluate('''() => ({width:innerWidth,client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})''')
                    print('VIEWPORT_CON_DATOS',json.dumps(layout),flush=True)
                    assert layout['scroll'] == layout['client'], f'desbordamiento con datos {layout}'
                    page.screenshot(path=str(output/f'08c07_{width}_datos.png'),full_page=True)
                page.set_viewport_size({'width':1366,'height':900})
                page.locator('#fechaInicioReporte').fill(local(end-3600)); page.locator('#fechaFinReporte').fill(local(end))
                with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url, timeout=120000) as info:
                    page.locator('#solarFiltro button[type=submit]').click()
                data=info.value.json()
                page.wait_for_function("document.querySelector('#solarEstado').textContent.startsWith('Consulta cargada')")
                for button,fmt in [('solarCsv','csv'),('solarExcel','xlsx')]:
                    with page.expect_download(timeout=120000) as dl:
                        page.locator('#'+button).click()
                    file=Path(td)/('report.'+fmt); dl.value.save_as(file)
                    if fmt=='csv':
                        parsed=list(csv.DictReader(io.StringIO(file.read_text(encoding='utf-8-sig'))))
                        row=next(x for x in parsed if x['device_id']=='29' and x['variable']=='exportacion_periodo')
                        val=float(row['valor']); assert row['inicio_utc']==str(end-3600) and row['fin_utc']==str(end)
                    else:
                        wb=load_workbook(file,read_only=True,data_only=True)
                        rows=list(wb.active.values)
                        wb.close()
                        row=next(x for x in rows[1:] if x[4]=='29' and x[5]=='exportacion_periodo')
                        val=row[6]; assert row[0]==end-3600 and row[1]==end
                    assert val==data['dispositivos']['29']['exportacion_periodo']['kwh']
                    print('EXPORT',fmt,'bytes',file.stat().st_size,'kwh',val,'OK',flush=True)
                browser.close()
        finally:
            server.shutdown()

if __name__=='__main__': run()
