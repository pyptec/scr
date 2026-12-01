"""Integración aislada: histórico Eastron reutilizado y segunda rama sintética.
Ejecutar: python -B tests/integracion_historica_08c10.py RUTA_ORIGEN RUTA_DESTINO
Destino debe no existir y estar excluido por Git. No opera sobre Raspberry.
"""
import csv, hashlib, io, json, sqlite3, sys, time, types
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for part in iter(lambda:f.read(1048576),b''): h.update(part)
    return h.hexdigest()

def main(source, target):
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target or target.exists(): raise SystemExit('Destino existente o igual al origen')
    original_hash=sha(source)
    orig=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)
    assert orig.execute('pragma integrity_check').fetchone()[0]=='ok'
    dest=sqlite3.connect(target)
    orig.backup(dest)
    raw_hash=sha(target)
    rows=orig.execute("SELECT timestamp_utc,unit_id,valor,created_at FROM mediciones_detalle WHERE TRIM(device_id)='31' AND unit_id IN (61,100,104) ORDER BY CAST(timestamp_utc AS INTEGER),id").fetchall()
    assert len(rows)==35643
    times=[int(r[0]) for r in rows if r[1]==104]; last=max(times); first=min(times)
    dest.execute("INSERT OR IGNORE INTO gateways(gateway_id,nombre) VALUES(10,'Gateway de pruebas derivadas')")
    for d,name in ((29,'Eastron 31 reutilizado - prueba'),(30,'Sintetico derivado de Eastron 31')):
        assert not dest.execute('SELECT 1 FROM dispositivos WHERE device_id=?',(d,)).fetchone()
        dest.execute('INSERT INTO dispositivos(device_id,gateway_id,nombre) VALUES(?,10,?)',(d,name))
    def derived():
        for ts,unit,value,created in rows:
            t=int(ts)
            yield (str(t),10,'29','device',unit,value,created)
            if last-43200 <= t < last-40500: continue
            skew=300 if t>=last-7200 else 60
            yield (str(t+skew),10,'30','device',unit,value*0.6,created)
    dest.executemany('INSERT INTO mediciones_detalle(timestamp_utc,gateway_id,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?,?)',derived())
    dest.commit()
    assert dest.execute('pragma integrity_check').fetchone()[0]=='ok'
    counts=dest.execute("select device_id,unit_id,count(*) from mediciones_detalle where device_id in ('29','30','31') and unit_id in (61,100,104) group by device_id,unit_id order by device_id,unit_id").fetchall()
    assert dest.execute("select count(*) from (select timestamp_utc,unit_id,valor from mediciones_detalle where device_id='31' and unit_id in (61,100,104) except select timestamp_utc,unit_id,valor from mediciones_detalle where device_id='29')").fetchone()[0]==0
    synthetic=dest.execute("select timestamp_utc,unit_id,valor from mediciones_detalle where device_id='30' order by cast(timestamp_utc as integer),id").fetchall()
    ref={(str(int(t)+(300 if int(t)>=last-7200 else 60)),u):v*.6 for t,u,v,_ in rows if not last-43200<=int(t)<last-40500}
    assert len(synthetic)==len(ref)
    assert all((t,u) in ref and abs(v-ref[t,u])<1e-8 for t,u,v in synthetic)
    dest.close(); orig.close()
    print('SOURCE_SHA256',original_hash,'BACKUP_SHA256',raw_hash,'DERIVED_SHA256',sha(target),flush=True)
    print('COUNTS',json.dumps(counts),'RANGE',first,last,flush=True)
    sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=Mock())
    with patch('db.samee100_db.init_db'):
        import api.app as app
    def get_conn():
        c=sqlite3.connect(target.as_uri()+'?mode=ro',uri=True); c.row_factory=sqlite3.Row; return c
    app.get_conn=get_conn
    db=get_conn()
    energy=db.execute("select cast(timestamp_utc as integer),valor from mediciones_detalle where device_id='29' and unit_id=104 order by cast(timestamp_utc as integer),id").fetchall()
    positive=None
    for i in range(len(energy)-7):
        a,b=energy[i],energy[i+6]
        if b[1]>a[1] and 3000<=b[0]-a[0]<=4200 and all(energy[j+1][0]-energy[j][0]<=1200 for j in range(i,i+6)) and b[0]<last-43200:
            positive=(a[0]+120,b[0]-120); break
    if not positive: raise AssertionError('No se encontró período positivo de referencia')
    gap=max(zip(times,times[1:]),key=lambda pair:pair[1]-pair[0]); gap=tuple(sorted(gap))
    ranges={'hora':(last-3600,last),'dia':(last-86400,last),'semana':(last-604800,last),'mes':(last-2592000,last),'historico':(first,last+301),'laguna':(gap[0],gap[1]),'sin_lecturas':(gap[0]+2400,gap[1]-2400),'alineacion_insuficiente':(last-3600,last),'interpolacion_y_torta':positive}
    now=int(time.time()); assert max(b for a,b in ranges.values())<=now
    def independent(device,start,end):
        rr=db.execute("select cast(timestamp_utc as integer),valor from mediciones_detalle where device_id=? and unit_id=104 and cast(timestamp_utc as integer) between ? and ? order by cast(timestamp_utc as integer),id",(str(device),start-1200,end+1200)).fetchall()
        left=[x for x in rr if x[0]<=start]; right=[x for x in rr if x[0]>=end]
        if not left or not right:return None
        seq=[x for x in rr if left[-1][0]<=x[0]<=right[0][0]]
        if len(seq)<2 or any(b[0]-a[0]>1200 or b[1]<a[1] or a[1]<0 for a,b in zip(seq,seq[1:])) or seq[-1][1]<0:return None
        def at(t):
            for x in seq:
                if x[0]==t:return x[1]
            for a,b in zip(seq,seq[1:]):
                if a[0]<t<b[0]: return a[1]+(b[1]-a[1])*(t-a[0])/(b[0]-a[0])
        return round(at(end)-at(start),3)
    client=app.app.test_client()
    for name,(start,end) in ranges.items():
        t0=time.perf_counter(); response=client.get(f'/api/solar/consolidado?inicio={start}&fin={end}&visual=1'); elapsed=time.perf_counter()-t0
        assert response.status_code==200,(name,response.status_code,response.data[:300]); data=response.get_json()
        assert (data['inicio_utc'],data['fin_utc'],data['intervalo'])==(start,end,'[inicio, fin)')
        for d in (29,30):
            actual=data['dispositivos'][str(d)]['exportacion_periodo']['kwh']; expected=independent(d,start,end)
            assert actual==expected,(name,d,actual,expected)
        values=[data['dispositivos'][str(d)]['exportacion_periodo']['kwh'] for d in (29,30)]
        if all(v is not None for v in values):
            assert data['exportacion_total_kwh']['valor']==round(sum(values),3)
            if sum(values)>0:
                assert data['participacion_porcentaje']=={str(d):round(values[i]*100/round(sum(values),3),2) for i,d in enumerate((29,30))}
        else: assert data['participacion_porcentaje']=={'29':None,'30':None}
        print('CASE',json.dumps({'name':name,'start':start,'end':end,'seconds':round(elapsed,3),'bytes':len(response.data),'power':[data['dispositivos'][str(d)]['potencia_kw'] for d in (29,30)],'power_total':data['potencia_total_kw'],'energy':values,'quality':[data['dispositivos'][str(d)]['exportacion_periodo']['quality'] for d in (29,30)],'shares':data['participacion_porcentaje'],'shares_quality':data['participacion_quality']},ensure_ascii=False),flush=True)
    # Referencia independiente de la unión temporal causal de potencia.
    for label in ('hora','interpolacion_y_torta'):
        start,end=ranges[label]
        raw=client.get(f'/api/solar/consolidado?inicio={start}&fin={end}').get_json()
        branch={}
        for d in ('29','30'):
            branch[d]=db.execute("select cast(timestamp_utc as integer),valor from mediciones_detalle where device_id=? and unit_id=61 and cast(timestamp_utc as integer)>=? and cast(timestamp_utc as integer)<? order by cast(timestamp_utc as integer),id",(d,start,end)).fetchall()
            assert [(p['timestamp_utc'],p['valor']) for p in raw['dispositivos'][d]['potencia_serie_kw']]==[tuple(r) for r in branch[d]]
        timeline=sorted({r[0] for samples in branch.values() for r in samples})
        expected=[]
        for t in timeline:
            latest=[next((r for r in reversed(branch[d]) if r[0]<=t),None) for d in ('29','30')]
            aligned=all(x is not None and t-x[0]<=120 for x in latest)
            expected.append((t,round(sum(x[1] for x in latest),3) if aligned else None))
        actual=[(x['timestamp_utc'],x['valor']) for x in raw['potencia_total_serie_kw']]
        assert actual==expected
        print('POWER_ALIGNMENT',label,'points',len(expected),'valid',sum(x[1] is not None for x in expected),'invalid',sum(x[1] is None for x in expected),flush=True)
        if label=='hora': assert any(x[1] is None for x in expected)
        else: assert any(x[1] is not None for x in expected)
    start,end=positive
    exports=[]
    for fmt in ('csv','xlsx'):
        t0=time.perf_counter(); response=client.get(f'/api/solar/exportar?inicio={start}&fin={end}&formato={fmt}'); assert response.status_code==200
        payload=response.data
        if fmt=='csv': out=list(csv.reader(io.StringIO(payload.decode('utf-8-sig'))))
        else:
            book=load_workbook(io.BytesIO(payload),read_only=True,data_only=True)
            out=[['' if x is None else str(x) for x in r] for sheet in book for r in sheet.values]; book.close()
        exports.append(out); print('EXPORT',fmt,'bytes',len(payload),'rows',len(out),'seconds',round(time.perf_counter()-t0,3),flush=True)
    assert len(exports[0])==len(exports[1])
    for a,b in zip(*exports):
        assert len(a)==len(b)
        for x,y in zip(a,b):
            try: assert float(x)==float(y),(x,y)
            except ValueError: assert x==y,(x,y)
    assert all(r[0]==str(start) and r[1]==str(end) for r in exports[0][1:])
    assert sha(source)==original_hash
    print('INTEGRITY_SOURCE_UNCHANGED',original_hash,'PASS',flush=True)
    print('POSITIVE_INTERVAL',start,end,flush=True)
    db.close()

if __name__=='__main__':
    if len(sys.argv)!=3: raise SystemExit(__doc__)
    main(*sys.argv[1:])
