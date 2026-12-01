"""Comparación antes/después sobre datos sintéticos; pasa la ruta del módulo previo."""
import gc, hashlib, importlib.util, json, sqlite3, sys, tempfile, time, tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
import db.solar_consolidado as new

def load(path):
    spec=importlib.util.spec_from_file_location('solar_previo',path); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module

def run(old):
    with tempfile.TemporaryDirectory(prefix='samee_compare_') as td:
        path=Path(td)/'synthetic.db'; c=sqlite3.connect(path)
        c.executescript((ROOT/'db/schema.sql').read_text(encoding='utf-8'))
        c.executemany('INSERT INTO dispositivos(device_id,gateway_id) VALUES(?,10)',[(29,),(30,)])
        end=int(time.time())//600*600-600; first=end-365*86400
        c.executemany('INSERT INTO mediciones_detalle(timestamp_utc,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?)',((str(t),str(d),'device',u,float(i if u==104 else (i%20)-5),'sintetico') for d in (29,30) for i,t in enumerate(range(first,end+601,600)) for u in (61,104)))
        c.commit(); c.close()
        for label,seconds in [('hora',3600),('dia',86400),('semana',604800),('mes',2592000),('anio',31536000)]:
            hashes=[]
            for name,module in [('antes',old),('despues',new)]:
                gc.collect(); c=sqlite3.connect(path); tracemalloc.start(); wall=time.perf_counter(); cpu=time.process_time()
                result=module.resumen(c,end-seconds,end,end); wall=time.perf_counter()-wall; cpu=time.process_time()-cpu
                _,peak=tracemalloc.get_traced_memory(); tracemalloc.stop(); c.close()
                encoded=json.dumps(result,sort_keys=True,separators=(',',':')).encode(); digest=hashlib.sha256(encoded).hexdigest(); hashes.append(digest)
                print('CONSULTA',json.dumps({'rango':label,'version':name,'segundos':round(wall,3),'cpu_segundos':round(cpu,3),'pico_python_bytes':peak,'json_bytes':len(encoded),'puntos_potencia':len(result['potencia_total_serie_kw'])}),flush=True)
                del result,encoded
            assert hashes[0]==hashes[1],label
            print('IGUAL',label,hashes[0],flush=True)
        def concurrent(module):
            def query(_):
                db=sqlite3.connect(path)
                try: return module.resumen(db,end-86400,end,end)['exportacion_total_kwh']
                finally: db.close()
            cpu=time.process_time(); wall=time.perf_counter()
            with ThreadPoolExecutor(max_workers=2) as pool: values=list(pool.map(query,range(2)))
            return values,round(time.perf_counter()-wall,3),round(time.process_time()-cpu,3)
        old_values,old_wall,old_cpu=concurrent(old); new_values,new_wall,new_cpu=concurrent(new)
        assert old_values==new_values
        print('CONCURRENCIA',json.dumps({'consultas':2,'rango':'dia','antes_s':old_wall,'despues_s':new_wall,'cpu_antes_s':old_cpu,'cpu_despues_s':new_cpu,'resultados_iguales':True}),flush=True)

if __name__=='__main__': run(load(sys.argv[1]))
