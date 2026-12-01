"""Capacidad de exportación solar en PC con SQLite temporal sintética."""
import csv, io, json, sqlite3, sys, tempfile, time, tracemalloc, types
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=lambda *a,**k:None)
sys.modules['util']=types.ModuleType('util')
import db.samee100_db as database
database.init_db=lambda:None
import api.app as module
from openpyxl import load_workbook

def run():
    with tempfile.TemporaryDirectory(prefix='samee_capacity_') as td:
        path=Path(td)/'datos.db'; conn=sqlite3.connect(path)
        conn.executescript((ROOT/'db/schema.sql').read_text(encoding='utf-8'))
        conn.executemany('INSERT INTO dispositivos(device_id,gateway_id) VALUES(?,10)',[(29,),(30,)])
        end=int(time.time())//600*600-600; start=end-30*86400; n=30*144
        conn.executemany('INSERT INTO mediciones_detalle(timestamp_utc,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?)',((str(start+i*600),str(d),'device',u,float(i if u==104 else i%20),'sintetico') for d in (29,30) for i in range(n+1) for u in (61,104)))
        conn.commit(); conn.close()
        def get_conn():
            c=sqlite3.connect(path); c.row_factory=sqlite3.Row; return c
        module.get_conn=get_conn
        for fmt in ('csv','xlsx'):
            client=module.app.test_client(); tracemalloc.start(); wall=time.perf_counter(); cpu=time.process_time()
            response=client.get(f'/api/solar/exportar?inicio={start}&fin={end}&formato={fmt}',buffered=True)
            body=response.get_data(); elapsed=time.perf_counter()-wall; cpu=time.process_time()-cpu
            _,peak=tracemalloc.get_traced_memory(); tracemalloc.stop()
            if response.status_code != 200: raise RuntimeError(f'HTTP {response.status_code}')
            if fmt=='csv': count=sum(1 for _ in csv.reader(io.StringIO(body.decode('utf-8-sig'))))
            else:
                wb=load_workbook(io.BytesIO(body),read_only=True,data_only=True)
                count=sum(1 for ws in wb for _ in ws.values); wb.close()
            print('EXPORT',json.dumps({'formato':fmt,'dias':30,'filas_incluida_cabecera':count,'bytes':len(body),'segundos':round(elapsed,3),'cpu_segundos':round(cpu,3),'pico_python_bytes':peak}),flush=True)
if __name__=='__main__': run()
