"""Arranque real y aislamiento del modo demostración, sin tocar bases originales."""
import hashlib, os, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ORIGINALS=[ROOT/'data/samee100.db',ROOT/'data/integracion_08c10_v3.db']
DEMO=(ROOT/'data/demo_08c14_20261202_a.db').resolve()
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
class DemoSecurity(unittest.TestCase):
 @classmethod
 def setUpClass(cls): cls.before=[digest(p) for p in ORIGINALS]
 @classmethod
 def tearDownClass(cls):
  if cls.before != [digest(p) for p in ORIGINALS]: raise AssertionError('Bases originales alteradas')
 def launch(self, selected, demo, code):
  env=os.environ.copy(); env['SAMEE_DB_PATH']=str(selected)
  if demo is None: env.pop('SAMEE_DEMO_DB',None)
  else: env['SAMEE_DEMO_DB']=str(demo)
  env['PYTHONDONTWRITEBYTECODE']='1'
  env['PYTHONPATH']=str(ROOT)+os.pathsep+env.get('PYTHONPATH','')
  with tempfile.TemporaryDirectory(prefix='samee_start_') as cwd:
   return subprocess.run([sys.executable,'-B','-c',code],cwd=cwd,env=env,text=True,capture_output=True,timeout=30)
 def test_normal_without_demo(self):
  code="import api.app as a; assert not a.DEMO_MODE; c=a.app.test_client(); r=c.get('/dashboard'); assert r.status_code==200 and b'MODO DEMOSTR' not in r.data"
  p=self.launch(ORIGINALS[1],None,code); self.assertEqual(p.returncode,0,p.stderr)
 def test_unmarked_database_rejected(self):
  with tempfile.TemporaryDirectory(prefix='samee_unmarked_') as tmp:
   path=Path(tmp)/'unmarked.db'
   conn=sqlite3.connect(path); conn.execute('CREATE TABLE sample (id INTEGER)'); conn.close()
   before=digest(path); p=self.launch(path,path,'import api.app')
   self.assertNotEqual(p.returncode,0); self.assertEqual(digest(path),before)
 def test_demo_readonly_and_no_network(self):
  code="""import socket, sqlite3
socket.socket.connect = lambda *a, **kw: (_ for _ in ()).throw(AssertionError('unexpected outbound connection'))
import api.app as a
assert a.DEMO_MODE
conn=a.get_conn()
try:
 try: conn.execute('CREATE TABLE forbidden (id INTEGER)'); raise AssertionError('base escribible')
 except sqlite3.OperationalError as exc: assert 'readonly' in str(exc).lower()
finally: conn.close()
c=a.app.test_client()
assert c.get('/dashboard').status_code == 200
assert c.get('/api/j1939/status').status_code == 403
assert c.post('/api/j1939/capture/start').status_code == 403
assert c.post('/api/solar/consolidado').status_code == 403
assert c.get('/api/estado').json['gateway'] == 'SIMULACIÓN'
"""
  before=digest(DEMO); p=self.launch(DEMO,DEMO,code); self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(digest(DEMO),before)
if __name__=='__main__': unittest.main()
