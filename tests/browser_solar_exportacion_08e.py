"""Navegador local con fixture sintético basado en lecturas de campo informadas."""
import os, sqlite3, sys, tempfile, threading, uuid, csv, io
from openpyxl import load_workbook
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
with tempfile.TemporaryDirectory(prefix='samee_08d_browser_') as temp:
    path = Path(temp) / 'synthetic.db'
    db = sqlite3.connect(path)
    db.executescript((ROOT / 'db/schema.sql').read_text(encoding='utf-8'))
    db.execute('CREATE TABLE samee_demo_metadata(marker TEXT)')
    db.execute("INSERT INTO samee_demo_metadata VALUES('SAMEE200_SIMULACION_08C14')")
    db.executemany('INSERT INTO dispositivos(device_id,gateway_id,nombre) VALUES(?,17,?)', [(60,'ME337-1 SIMULADO'),(61,'ME337-2 SIMULADO')])
    start = int(datetime(2026,12,7,18,45,tzinfo=timezone.utc).timestamp())
    for device, offsets, powers, counters, reverse in (
        (60,[0,600,1200,1800,2400],[7.2,7.1,-1.0,7.4,8.7],[46,47,48,49,51],9),
        (61,[2,602,1203,1803,2403],[10.4,10.2,8.2,10.8,12.4],[91,93,94,96,98],0)):
        for offset, power, counter in zip(offsets,powers,counters):
            for unit, value in ((61,power),(100,counter),(104,reverse)):
                db.execute('INSERT INTO mediciones_detalle(timestamp_utc,device_id,gateway_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?,?)', (str(start+offset),str(device),17,'device',unit,value,'synthetic'))
    db.commit(); db.close()
    os.environ['SAMEE_DB_PATH'] = os.environ['SAMEE_DEMO_DB'] = str(path)
    import api.app as module
    module._solar_branches = lambda: {d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
    server = make_server('127.0.0.1',0,module.app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
            base = f'http://127.0.0.1:{server.server_port}'
            for width in (1366,768,390,360):
                page = browser.new_page(viewport={'width':width,'height':900})
                errors=[]; page.on('pageerror',lambda error: errors.append(str(error)))
                page.goto(base+'/dashboard/resumen',wait_until='load')
                page.locator('#fechaInicioReporte').fill('2026-12-07T13:45')
                page.locator('#fechaFinReporte').fill('2026-12-07T14:26')
                with page.expect_response(lambda response: '/api/solar/consolidado?' in response.url and response.status == 200) as captured:
                    page.locator('#solarFiltro').evaluate("el => el.requestSubmit()")
                data=captured.value.json()
                assert data['generacion_total_kwh']['valor'] > 0, data
                assert data['exportacion_total_kwh']['valor'] is None or data['exportacion_total_kwh']['valor'] == 0
                assert data['generacion_total_kwh']['quality'] == 'discontinuidad_metrologica_incierta'
                assert data['participacion_generacion_quality'] == 'provisional_discontinuidad_metrologica'
                assert all(value is not None for value in data['participacion_generacion_porcentaje'].values())
                assert all(data['dispositivos'][str(device)]['coherencia_diagnostica']['quality'] == 'diagnostico' for device in (60,61))
                page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')")
                assert 'provisional por incertidumbre metrológica' in page.locator('#solarParticipation').inner_text().lower()
                assert data['economico_generacion']['provisional'] is True
                assert data['economico_generacion']['total']['valor_cop'] is not None
                assert page.locator('#solarVT').inner_text().startswith('COP ')
                assert 'provisional' in page.locator('#vista-resumen .resumen-kpis').inner_text().lower()
                page.wait_for_function("() => !!Chart.getChart('participacionEconomica')")
                assert 'discontinuidad_metrologica_incierta' not in page.locator('#vista-resumen .resumen-kpis').inner_text()
                expected = page.evaluate("value => `${Number(value).toLocaleString('es-CO',{maximumFractionDigits:3})} kWh`", data['generacion_total_kwh']['valor'])
                assert page.locator('#solarET').inner_text() == expected
                plotted = page.evaluate("() => Chart.getChart('solarEnergy').data.datasets[2].data.map(p => p.y)")
                assert plotted == [point['total_kwh'] for point in data['generacion_serie_kwh']]
                assert page.evaluate("() => Chart.getChart('solarEnergy').data.datasets.some(d => d.data.some(p => p.y > 0))")
                assert page.evaluate("() => Chart.getChart('solarPower').data.datasets.some(d => d.data.some(p => p.y > 0))")
                assert page.evaluate('document.documentElement.clientWidth===document.documentElement.scrollWidth')
                name = f'08d_epimp_{width}_{uuid.uuid4().hex}.png'
                page.screenshot(path=str(ROOT/'docs/bitacora'/name),full_page=True)
                print('PASS_SYNTHETIC',width,data['generacion_total_kwh'],name,flush=True)
                for view in ('detalle','economico','calidad','reportes'):
                    page.goto(base+'/dashboard/'+view,wait_until='load')
                    page.locator('#fechaInicioReporte').fill('2026-12-07T13:45')
                    page.locator('#fechaFinReporte').fill('2026-12-07T14:26')
                    with page.expect_response(lambda response: '/api/solar/consolidado?' in response.url and response.status == 200) as response:
                        page.locator('#solarFiltro').evaluate('el => el.requestSubmit()')
                    assert response.value.json()['generacion_total_kwh']['valor'] == data['generacion_total_kwh']['valor']
                    page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')")
                    assert page.locator('#vista-'+view).is_visible()
                    if view == 'detalle':
                        assert page.locator('#vista-detalle [data-copy="solarET"]').inner_text() == expected
                        assert page.locator('#vista-detalle [data-copy="solarVT"]').inner_text() == page.locator('#solarVT').inner_text()
                        assert 'Mediciones en verificación' in page.locator('#vista-detalle').inner_text()
                        assert page.locator('#detalleMax').inner_text().startswith(str(data['potencia_periodo']['maximo_kw']).replace('.', ','))
                        assert 'muestras' in page.locator('#detalleMedia').inner_text()
                        specific = page.evaluate("x => `${(x / 268.515).toLocaleString('es-CO',{maximumFractionDigits:3})} kWh/kWp`", data['generacion_total_kwh']['valor'])
                        assert page.locator('#detalleEspecifica').inner_text() == specific
                        assert 'Sin lectura vigente' in page.locator('#solarP29').inner_text()
                        assert 'kW' in page.locator('#detalleUltima1').inner_text()
                        assert page.evaluate("() => Chart.getChart('solarPowerDetail').data.datasets[0].data.some(p => p.y < 0)")
                        assert page.evaluate("() => Chart.getChart('solarPowerDetail').data.datasets.map(x => x.label).join(',')") == 'ME337-1,ME337-2,Total'
                        for legacy in ('Consumo Periodo', 'Ahorro Estimado', 'CO₂ Evitado', 'Potencia Activa Total -'):
                            assert legacy not in page.locator('#vista-detalle').inner_text()
                    if view == 'reportes':
                        assert page.locator('#vista-reportes [data-copy="solarET"]').inner_text() == expected
                        assert page.locator('#vista-reportes [data-copy="solarE29"]').inner_text() == page.locator('#solarE29').inner_text()
                        assert page.locator('#vista-reportes [data-copy="solarE30"]').inner_text() == page.locator('#solarE30').inner_text()
                        assert page.locator('#vista-reportes [data-copy="solarVT"]').inner_text() == page.locator('#solarVT').inner_text()
                        assert 'EPExp' in page.locator('#vista-reportes').inner_text()
                        assert 'Mediciones en verificaci' in page.locator('#vista-reportes').inner_text()
                        assert page.locator('#reporteInversa').inner_text() != ''
                        from urllib.parse import parse_qs, urlparse
                        downloads = {}
                        for button, ext, economic in (('descargarEnergiaCsv','csv',False), ('descargarEnergiaExcel','xlsx',False), ('descargarEconomicoCsv','csv',True), ('descargarEconomicoExcel','xlsx',True)):
                            with page.expect_download() as downloaded, page.expect_response(lambda r: '/api/solar/exportar?' in r.url) as received:
                                page.locator('#'+button).click()
                            result = downloaded.value
                            assert result.suggested_filename.startswith('solar_'+('economico' if economic else 'energetico')+'_')
                            assert result.suggested_filename.endswith('.'+ext)
                            response = received.value
                            params = parse_qs(urlparse(response.url).query)
                            assert params.get('formato') == [ext]
                            assert params.get('economico') == (['1'] if economic else None)
                            assert response.status == 200
                            assert ('text/csv' if ext == 'csv' else 'spreadsheetml') in response.headers['content-type']
                            payload = Path(result.path()).read_bytes()
                            assert len(payload) > 100
                            if ext == 'csv':
                                rows = list(csv.reader(io.StringIO(payload.decode('utf-8-sig'))))
                            else:
                                book=load_workbook(io.BytesIO(payload),read_only=True,data_only=True)
                                rows=list(book.active.values); book.close()
                            assert 'generacion_periodo' in [row[5] for row in rows[1:]]
                            assert len(rows[0]) == (23 if economic else 16)
                            assert ('valor_cop' in rows[0]) == economic
                            downloads[economic,ext] = rows
                        for economic in (False,True):
                            csv_rows, excel_rows = downloads[economic,'csv'], downloads[economic,'xlsx']
                            assert len(csv_rows) == len(excel_rows)
                            for csv_row, excel_row in zip(csv_rows,excel_rows):
                                assert len(csv_row) == len(csv_rows[0])
                                assert len(excel_row) <= len(excel_rows[0])
                                excel_row = list(excel_row) + [None] * (len(excel_rows[0]) - len(excel_row))
                                for left,right in zip(csv_row,excel_row):
                                    if right is None: assert left == ''
                                    elif isinstance(right,bool): assert left == str(right)
                                    elif isinstance(right,(int,float)): assert __import__('math').isclose(float(left),float(right),rel_tol=1e-14,abs_tol=1e-9)
                                    else: assert left == str(right)
                        # Real empty interval, using the synthetic SQLite fixture.
                        page.locator('#fechaInicioReporte').fill('2026-12-05T13:45')
                        page.locator('#fechaFinReporte').fill('2026-12-05T14:26')
                        with page.expect_response(lambda r: '/api/solar/consolidado?' in r.url and r.status == 200):
                            page.locator('#solarFiltro').evaluate('el => el.requestSubmit()')
                        page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')")
                        for button in ('descargarEconomicoCsv','descargarEconomicoExcel'):
                            with page.expect_response(lambda r: '/api/solar/exportar?' in r.url) as empty:
                                page.locator('#'+button).click()
                            assert empty.value.status == 404
                            assert 'No hay lecturas' in empty.value.json()['error']
                            page.wait_for_function("document.querySelector('#exportacionEstado').textContent.includes('No hay lecturas')")
                        page.locator('#solarTarifa').fill('-1')
                        assert page.locator('#descargarEconomicoCsv').is_disabled()
                        assert 'inv' in page.locator('#solarTarifaEstado').inner_text().lower()
                        page.locator('#solarTarifaRestablecer').click()
                        for status, message in ((400,'limite excedido'), (429,'exportacion ocupada'), (500,'error interno'), (404,'sin datos')):
                            page.route('**/api/solar/exportar?**', lambda route, request, code=status, text=message: route.fulfill(status=code, content_type='application/json', body=__import__('json').dumps({'error':text})))
                            page.locator('#descargarEconomicoCsv').click()
                            page.wait_for_function("text => document.querySelector('#exportacionEstado').textContent === text", arg=message)
                            page.unroute('**/api/solar/exportar?**')
                        print('DOWNLOAD_SYNTHETIC',width,flush=True)
                    assert page.evaluate('document.documentElement.clientWidth===document.documentElement.scrollWidth')
                    evidence = f'08d_epimp_{width}_{view}_{uuid.uuid4().hex}.png'
                    page.screenshot(path=str(ROOT/'docs/bitacora'/evidence),full_page=True)
                    print('VIEW_SYNTHETIC',width,view,evidence,flush=True)
                assert not errors, errors
                page.close()
            browser.close()
    finally:
        server.shutdown(); server.server_close()
