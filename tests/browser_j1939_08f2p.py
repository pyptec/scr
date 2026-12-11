"""Vista aislada del historial con respuestas sintéticas; sin acceso a equipos."""
import json
import os
import uuid
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
session={'session_id':'fixture','observed_from_utc':'2026-12-10T10:47:12Z','started_at_utc':None,
         'ended_at_utc':'2026-12-10T10:57:27Z','stop_event_id':'stop','start_event_id':None,
         'duration_seconds':None,'elapsed_seconds':615,'elapsed_reference':'first_observed_running',
         'verified_seconds':563.5,'status':'INDETERMINADA','quality':'INCOMPLETE','initial_rpm':1823,
         'rpm_max':1827.5,'final_rpm':0,'hourmeter_observations':{},'coolant_observations':{},
         'dc_voltage_observations':{},'observation_gaps':[],'prior_observation_context':[],
         'events':[],'evidence':[],'warnings':['unconfirmed_start']}
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    page=browser.new_page(viewport={'width':1366,'height':900})
    page.set_content('<meta name="viewport" content="width=device-width, initial-scale=1"><h1>SIMULACIÓN — HISTORIAL J1939</h1><div id="engineLatest"></div><div id="engineLastSession"></div><div id="engineHistory"></div><button id="engineMore">Más sesiones</button><pre id="engineDetail"></pre>')
    page.add_style_tag(content=(ROOT/'static/css/dashboard.css').read_text(encoding='utf-8'))
    page.evaluate('''s => { window.syntheticSession=s; window.fetch=async url=>({ok:true,json:async()=>url.includes('/status')?{engineIntegration:{enabled:true}}:url.endsWith('/latest')?{signals:[],engine:{state:'UNKNOWN'}}:url.includes('?')?{sessions:[s]}:s}); }''',session)
    page.add_script_tag(path=os.environ.get('SAMEE_TEST_HISTORY_JS', str(ROOT/'static/js/j1939_history.js')))
    page.wait_for_function("document.querySelector('#engineHistory').innerText.includes('INDETERMINADA')")
    assert 'inicio no confirmado' in page.locator('#engineHistory').inner_text()
    assert 'Ver detalles / Ocultar detalles' in page.locator('#engineLastSession').inner_text()
    page.locator('#engineLastSession summary').click()
    assert 'Tiempo verificado' in page.locator('#engineLastSession').inner_text()
    page.locator('#engineHistory button').click()
    assert 'Voltaje de batería' in page.locator('#engineDetail').inner_text()
    run=uuid.uuid4().hex[:10]
    for width in (390,1366):
        page.set_viewport_size({'width':width,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth === document.documentElement.clientWidth')
        out=ROOT/'docs/bitacora'/f'08f2p_{run}_componente_sintetico_{width}.png'
        page.screenshot(path=str(out),full_page=True)
        print('VISUAL_COMPONENTE_SINTETICO',width,out.name,flush=True)
    browser.close()
