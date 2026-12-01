from contextlib import closing
import csv
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from db import samee100_db as database

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_db(path, marker):
    conn = sqlite3.connect(path)
    conn.executescript((ROOT / 'db/schema.sql').read_text(encoding='utf-8'))
    conn.execute("INSERT INTO gateways(gateway_id,nombre) VALUES(10,'prueba')")
    conn.executemany("INSERT INTO dispositivos(device_id,gateway_id,nombre) VALUES(?,10,?)", [(29,'uno'),(30,'dos')])
    conn.executemany("INSERT INTO unidades(unit_id,name,simbol) VALUES(?,?,?)", [(61,'potencia','kW'),(104,'exportacion','kWh')])
    rows=[]
    for device,factor in ((29,1),(30,2)):
        for timestamp,increment in ((1000,0),(1600,1),(2200,2)):
            for unit,value in ((61,marker*factor),(104,100+factor*increment)):
                rows.append((str(timestamp),10,str(device),'device',unit,value,'test'))
    conn.executemany('INSERT INTO mediciones_detalle(timestamp_utc,gateway_id,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?,?)',rows)
    conn.commit(); conn.close()


CHILD = r'''
from contextlib import closing
import csv,io,json,sqlite3,sys,types
from unittest.mock import Mock,patch
from openpyxl import load_workbook
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=Mock())
sys.modules['util']=types.ModuleType('util')
import api.app as app
from db import samee100_db, kpi_solar
path,ro=samee100_db._db_selection()
with samee100_db.get_conn() as conn:
    try: conn.execute("CREATE TABLE denied(x)")
    except sqlite3.OperationalError: denied=True
    else: denied=False
client=app.app.test_client()
r=client.get('/api/solar/consolidado?inicio=1000&fin=2200&visual=1')
assert r.status_code==200,r.data
value=r.get_json()
assert value['dispositivos']['29']['exportacion_periodo']['kwh']==2
assert value['dispositivos']['30']['exportacion_periodo']['kwh']==4
assert value['exportacion_total_kwh']['valor']==6
assert kpi_solar.potencia_actual_kw() in (77,154)
series=client.get('/api/serie/61?inicio=1000&fin=2200&source_type=device')
assert series.status_code==200,series.data
variables=client.get('/api/variables')
assert variables.status_code==200 and variables.get_json()['total']>0
result=[]
for fmt in ('csv','xlsx'):
    response=client.get('/api/solar/exportar?inicio=1000&fin=2200&formato='+fmt)
    assert response.status_code==200
    if fmt=='csv': rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
    else:
        wb=load_workbook(io.BytesIO(response.data),read_only=True,data_only=True)
        rows=list(wb.active.values); wb.close()
    assert len(rows)>1
    result.append(len(rows))
assert result[0]==result[1]
assert denied and ro
print(json.dumps({'path':str(path),'read_only':ro,'denied':denied,'total_kwh':value['exportacion_total_kwh']['valor'],'kpi':kpi_solar.potencia_actual_kw(),'rows':result}))
'''


class SafeDatabaseTests(unittest.TestCase):
    def test_default_root_independent_and_existing_behaviour(self):
        with patch.dict(os.environ, {}, clear=True):
            path, read_only=database._db_selection()
            self.assertEqual(path,ROOT/'data'/'samee100.db')
            self.assertFalse(read_only)
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {}, clear=True), patch.object(database,'DB_PATH',Path(td)/'default.db'):
            database.init_db()
            with closing(database.get_conn()) as conn:
                self.assertEqual(conn.execute('PRAGMA journal_mode').fetchone()[0].lower(),'wal')
                conn.execute("INSERT INTO gateways(gateway_id,nombre) VALUES(9,'default')")
            self.assertTrue((Path(td)/'default.db').is_file())

    def test_missing_empty_invalid_database_do_not_create(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'absent.db'
            for value,exc in ((str(path),FileNotFoundError),('',ValueError),('   ',ValueError)):
                with self.subTest(value=value), patch.dict(os.environ,{'SAMEE_DB_PATH':value}):
                    with self.assertRaises(exc): database.init_db()
            self.assertFalse(path.exists())
            invalid=Path(td)/'invalid.db'; invalid.write_text('not sqlite')
            with patch.dict(os.environ,{'SAMEE_DB_PATH':str(invalid)}):
                with self.assertRaises(sqlite3.DatabaseError): database.init_db()

    def test_alternate_absolute_relative_and_cross_module_isolation(self):
        with tempfile.TemporaryDirectory(prefix='samee08c11_', dir=ROOT / 'data') as td:
            operational=Path(td)/'operational.db'; alternate=Path(td)/'alternate.db'
            make_db(operational,11); make_db(alternate,77)
            before=(digest(operational),digest(alternate))
            for path in (str(alternate),os.path.relpath(alternate,ROOT)):
                env=os.environ.copy(); env['SAMEE_DB_PATH']=path; env['PYTHONPATH']=str(ROOT)
                completed=subprocess.run([sys.executable,'-B','-c',CHILD],cwd=td,env=env,text=True,capture_output=True,timeout=60)
                self.assertEqual(completed.returncode,0,completed.stdout+'\n'+completed.stderr)
                self.assertEqual(json.loads(completed.stdout.splitlines()[-1])['path'],str(alternate.resolve()))
                self.assertEqual((digest(operational),digest(alternate)),before)


if __name__=='__main__': unittest.main()
