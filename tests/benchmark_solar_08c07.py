"""Benchmark comparativo local 08C-07; datos exclusivamente sintéticos."""
import gc
import json
import sqlite3
import sys
import tempfile
import threading
import time
import tracemalloc
import types
import urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=lambda *a,**k:None)
import db.samee100_db as database
database.init_db=lambda:None
import api.app as module
from werkzeug.serving import make_server

def main():
    with tempfile.TemporaryDirectory(prefix='samee_bench_') as td:
        path=Path(td)/'data.db'; c=sqlite3.connect(path)
        c.executescript((ROOT/'db/schema.sql').read_text(encoding='utf-8'))
        c.executemany('INSERT INTO dispositivos(device_id,gateway_id) VALUES(?,10)',[(29,),(30,)])
        end=int(time.time())//600*600-600; start=end-365*86400
        rows=((str(t),str(d),'device',u, float((n%100)-20) if u==61 else float(n*(d-28)), 'synthetic')
              for d in (29,30) for n,t in enumerate(range(start,end+601,600)) for u in (61,104))
        c.executemany('INSERT INTO mediciones_detalle(timestamp_utc,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?)',rows); c.commit()
        sql="""SELECT md.timestamp_utc,md.valor FROM mediciones_detalle md JOIN dispositivos d ON d.device_id=CAST(md.device_id AS INTEGER) WHERE TRIM(md.device_id)=? AND d.gateway_id=10 AND (md.gateway_id IS NULL OR md.gateway_id=10) AND (md.source_type='device' OR md.source_type IS NULL) AND md.unit_id=? AND md.timestamp_utc NOT GLOB '*[^0-9]*' AND md.timestamp_utc<>'' AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ? ORDER BY CAST(md.timestamp_utc AS INTEGER),md.id"""
        print('PLAN',json.dumps(c.execute('EXPLAIN QUERY PLAN '+sql,('29',61,start,end)).fetchall()),flush=True)
        print('FILAS',c.execute('SELECT count(*) FROM mediciones_detalle').fetchone()[0],flush=True); c.close()
        def get_conn():
            conn=sqlite3.connect(path); conn.row_factory=sqlite3.Row; return conn
        module.get_conn=get_conn
        server=make_server('127.0.0.1',0,module.app,threaded=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            payloads=[]
            for suffix in ('','&visual=1&limite_visual=1800'):
                gc.collect(); tracemalloc.start(); t=time.perf_counter()
                with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}/api/solar/consolidado?inicio={start}&fin={end}{suffix}',timeout=180) as r:
                    data=r.read()
                elapsed=time.perf_counter()-t; _,peak=tracemalloc.get_traced_memory(); tracemalloc.stop()
                result=json.loads(data); payloads.append(result)
                print('HTTP',json.dumps({'modo':'visual' if suffix else 'original','bytes':len(data),'segundos':round(elapsed,3),'pico_tracemalloc_bytes':peak,'potencia_29':len(result['dispositivos']['29']['potencia_serie_kw']),'potencia_30':len(result['dispositivos']['30']['potencia_serie_kw']),'total':len(result['potencia_total_serie_kw'])}),flush=True)
            for key in ('potencia_total_kw','exportacion_total_kwh','participacion_porcentaje','exportacion_serie_kwh'):
                assert payloads[0][key]==payloads[1][key],key
            for device in ('29','30'):
                assert payloads[0]['dispositivos'][device]['exportacion_periodo']==payloads[1]['dispositivos'][device]['exportacion_periodo']
            print('KPI_COBERTURA_ENERGIA_IGUALES',True,flush=True)
        finally:
            server.shutdown(); server.server_close()

if __name__=='__main__': main()
