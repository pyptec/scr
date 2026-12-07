"""Benchmark aislado EPImp: 10 minutos, dos ramas; no usa base productiva."""
import argparse, gc, json, os, platform, sqlite3, subprocess, sys, tempfile, time, tracemalloc, types
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=lambda *a,**k:None)
import db.samee100_db as database
database.init_db=lambda:None
import api.app as module
try:
    import psutil
except ImportError:
    psutil = None

parser=argparse.ArgumentParser()
parser.add_argument('--tracemalloc',action='store_true')
parser.add_argument('--original',action='store_true',help='Usa el algoritmo anterior de agrupación')
parser.add_argument('--profile-stages',action='store_true',help='Mide etapas aproximadas de XLSX')
parser.add_argument('--case-timeout',type=float,default=60,help='Límite por proceso en segundos, incluye preparación del fixture')
parser.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
parser.add_argument('--days',nargs='+',type=int,default=[1,30,90,365])
parser.add_argument('--operations',nargs='+',choices=['consolidado','dia','mes','csv','xlsx'],default=['consolidado','dia','mes','csv','xlsx'])
args=parser.parse_args()
def directory_bytes(folder):
    total=0
    for path in Path(folder).rglob('*'):
        try:
            if path.is_file(): total+=path.stat().st_size
        except OSError:
            pass
    return total

if not args.worker:
    if args.case_timeout <= 0:
        parser.error('--case-timeout debe ser positivo')
    case_failed=False
    for day in args.days:
        for operation in args.operations:
            with tempfile.TemporaryDirectory(prefix='samee_08d_case_') as case_folder:
                child_env=os.environ.copy(); child_env['TEMP']=child_env['TMP']=case_folder
                command=[sys.executable,str(Path(__file__).resolve()),'--worker','--days',str(day),'--operations',operation]
                if args.tracemalloc: command.append('--tracemalloc')
                if args.original: command.append('--original')
                if args.profile_stages: command.append('--profile-stages')
                before=time.perf_counter()
                proc=subprocess.Popen(command,env=child_env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
                peak_rss=peak_disk=0; timed_out=False
                monitor=psutil.Process(proc.pid) if psutil else None
                try:
                    while True:
                        try:
                            if monitor: peak_rss=max(peak_rss,monitor.memory_info().rss)
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                        peak_disk=max(peak_disk,directory_bytes(case_folder))
                        remaining=args.case_timeout-(time.perf_counter()-before)
                        if remaining <= 0:
                            timed_out=True; proc.kill(); output,errors=proc.communicate(); break
                        try:
                            output,errors=proc.communicate(timeout=min(0.25,remaining)); break
                        except subprocess.TimeoutExpired:
                            pass
                finally:
                    if proc.poll() is None:
                        proc.kill(); proc.communicate()
                print(output,end='',flush=True)
                resources={'dias':day,'operacion':operation,'rss_max_bytes':peak_rss if monitor else None,
                           'directorio_temporal_max_bytes':peak_disk,'incluye_fixture':True}
                print('RESOURCES',json.dumps(resources),flush=True)
                if timed_out:
                    case_failed=True
                    print('TIMEOUT',json.dumps({'dias':day,'operacion':operation,'limite_s':args.case_timeout,'duracion_s':round(time.perf_counter()-before,3),'incluye_fixture':True}),flush=True)
                elif proc.returncode:
                    case_failed=True
                    print('CASE_FAIL',json.dumps({'dias':day,'operacion':operation,'exit':proc.returncode,'stderr':errors[-2000:]}),flush=True)
    sys.exit(1 if case_failed else 0)
print('ENV',json.dumps({'platform':platform.platform(),'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'tracemalloc':args.tracemalloc}),flush=True)
if args.original:
    import db.solar_consolidado as consolidator
    consolidator.agrupaciones=consolidator._agrupaciones_original
if args.profile_stages:
    import db.solar_consolidado as consolidator
    import db.reporte_excel as reports
    from openpyxl import Workbook
    stages={'consulta_s':0.0,'consolidacion_s':0.0,'filas_s':0.0,'libro_s':0.0,'guardado_s':0.0}
    original_samples=consolidator._samples
    def timed_samples(*a,**kw):
        before=time.perf_counter()
        try: return original_samples(*a,**kw)
        finally: stages['consulta_s']+=time.perf_counter()-before
    consolidator._samples=timed_samples
    original_summary=consolidator.resumen
    depth=[0]
    def timed_summary(*a,**kw):
        outer=depth[0]==0; depth[0]+=1; before=time.perf_counter()
        try: return original_summary(*a,**kw)
        finally:
            depth[0]-=1
            if outer: stages['consolidacion_s']+=time.perf_counter()-before
    consolidator.resumen=timed_summary
    original_save=Workbook.save
    def timed_save(self,*a,**kw):
        before=time.perf_counter()
        try: return original_save(self,*a,**kw)
        finally: stages['guardado_s']+=time.perf_counter()-before
    Workbook.save=timed_save
    original_report=reports.crear_reporte_solar_consolidado
    def timed_report(rows,*a,**kw):
        def timed_rows():
            iterator=iter(rows)
            while True:
                before=time.perf_counter()
                try: row=next(iterator)
                except StopIteration: break
                stages['filas_s']+=time.perf_counter()-before
                yield row
        before=time.perf_counter()
        try: return original_report(timed_rows(),*a,**kw)
        finally: stages['libro_s']+=time.perf_counter()-before
    reports.crear_reporte_solar_consolidado=timed_report

with tempfile.TemporaryDirectory(prefix='samee_08d_benchmark_') as folder:
    path=Path(folder)/'synthetic.db'; c=sqlite3.connect(path)
    c.executescript((ROOT/'db/schema.sql').read_text(encoding='utf-8'))
    c.executemany('INSERT INTO dispositivos(device_id,gateway_id) VALUES(?,17)',[(60,),(61,)])
    end=int(time.time())//600*600-600; start=end-365*86400
    rows=((str(t+(d-60)*2),str(d),17,'device',u,float(n*(d-59)) if u==100 else (10.0 if u==61 else 0.0),'synthetic')
          for d in (60,61) for n,t in enumerate(range(start,end+601,600)) for u in (61,100,104))
    c.executemany('INSERT INTO mediciones_detalle(timestamp_utc,device_id,gateway_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?,?)',rows)
    c.commit(); print('ROWS',c.execute('SELECT count(*) FROM mediciones_detalle').fetchone()[0],flush=True); c.close()
    branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
    counts={'queries':0}
    def connect():
        db=sqlite3.connect(path); db.row_factory=sqlite3.Row
        db.set_trace_callback(lambda statement: counts.__setitem__('queries',counts['queries']+int(statement.lstrip().upper().startswith('SELECT'))))
        return db
    module.get_conn=connect; module._solar_branches=lambda:branches
    client=module.app.test_client()
    for days in args.days:
        begin=end-days*86400
        for name,url in [('consolidado',f'/api/solar/consolidado?inicio={begin}&fin={end}&visual=1'),
                         ('dia',f'/api/solar/agrupaciones?inicio={begin}&fin={end}&tipo=dia'),
                         ('mes',f'/api/solar/agrupaciones?inicio={begin}&fin={end}&tipo=mes'),
                         ('csv',f'/api/solar/exportar?inicio={begin}&fin={end}&formato=csv'),
                         ('xlsx',f'/api/solar/exportar?inicio={begin}&fin={end}&formato=xlsx')]:
            if name not in args.operations: continue
            if args.profile_stages:
                for key in stages: stages[key]=0.0
            gc.collect(); counts['queries']=0
            if args.tracemalloc: tracemalloc.start()
            before=time.perf_counter()
            response=client.get(url); size=sum(len(chunk) for chunk in response.response)
            elapsed=time.perf_counter()-before
            peak=tracemalloc.get_traced_memory()[1] if args.tracemalloc else None
            if args.tracemalloc: tracemalloc.stop()
            print('RESULT',json.dumps({'dias':days,'operacion':name,'status':response.status_code,'segundos':round(elapsed,3),'pico_bytes':peak,'sql_select_fuente':counts['queries'],'bytes':size,'instrumentado':args.tracemalloc}),flush=True)
            if args.profile_stages: print('STAGES',json.dumps({key:round(value,3) for key,value in stages.items()}),flush=True)
            if response.status_code!=200: raise RuntimeError(name)
