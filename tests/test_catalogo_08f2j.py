import ast
import sqlite3
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def catalog_sql():
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'api' / 'app.py').read_text(encoding='utf8'))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'api_variables')
    execute = next(n for n in ast.walk(function) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'execute')
    return ast.literal_eval(execute.args[0])


class Catalogo08F2J(unittest.TestCase):
    def test_equivalencia_y_plan(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript('''CREATE TABLE mediciones_detalle(gateway_id INTEGER, source_type TEXT, device_id TEXT, unit_id INTEGER, timestamp_utc TEXT);
        CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER, nombre TEXT, tipo TEXT, ubicacion TEXT);
        CREATE TABLE gateways(gateway_id INTEGER, nombre TEXT, cliente TEXT);
        CREATE TABLE unidades(unit_id INTEGER, name TEXT, simbol TEXT);
        CREATE INDEX idx_composite ON mediciones_detalle(gateway_id,source_type,device_id,unit_id,timestamp_utc);
        INSERT INTO dispositivos VALUES(60,17,'A','ME337','test');
        INSERT INTO gateways VALUES(17,'G','C'); INSERT INTO unidades VALUES(100,'EPImp','kWh');''')
        values = [(17, 'device', '60', 100, '1'), (None, None, ' 60 ', 100, '2'), (17, None, '', 100, '3'), (None, None, None, 100, '4')]
        db.executemany('INSERT INTO mediciones_detalle VALUES(?,?,?,?,?)', values * 5000)
        new = catalog_sql()
        old = new.replace('FROM (SELECT DISTINCT gateway_id, source_type, device_id, unit_id\n              FROM mediciones_detalle) md', 'FROM mediciones_detalle md')
        self.assertNotEqual(old, new)
        before = db.execute(old).fetchall()
        after = db.execute(new).fetchall()
        self.assertEqual(before, after)
        plan = ' '.join(str(row) for row in db.execute('EXPLAIN QUERY PLAN ' + new))
        self.assertIn('COVERING INDEX', plan)

    def test_benchmark_catalogo_sintetico(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript('''CREATE TABLE mediciones_detalle(gateway_id INTEGER,source_type TEXT,device_id TEXT,unit_id INTEGER,timestamp_utc TEXT);
        CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER,nombre TEXT,tipo TEXT,ubicacion TEXT);
        CREATE TABLE gateways(gateway_id INTEGER,nombre TEXT,cliente TEXT);
        CREATE TABLE unidades(unit_id INTEGER,name TEXT,simbol TEXT);
        CREATE INDEX idx_composite ON mediciones_detalle(gateway_id,source_type,device_id,unit_id,timestamp_utc);
        INSERT INTO dispositivos VALUES(60,17,'A','ME337','test'); INSERT INTO gateways VALUES(17,'G','C');''')
        db.executemany('INSERT INTO mediciones_detalle VALUES(?,?,?,?,?)', ((17,'device','60',n%20,str(n)) for n in range(100000)))
        sql = catalog_sql()
        old = sql.replace('FROM (SELECT DISTINCT gateway_id, source_type, device_id, unit_id\n              FROM mediciones_detalle) md', 'FROM mediciones_detalle md')
        t = time.perf_counter(); before = db.execute(old).fetchall(); old_time = time.perf_counter()-t
        t = time.perf_counter(); after = db.execute(sql).fetchall(); new_time = time.perf_counter()-t
        self.assertEqual(before, after)
        print(f'CATALOGO_SINTETICO rows=100000 previo={old_time:.3f}s nuevo={new_time:.3f}s')

    def test_excel_real_con_variable_seleccionada(self):
        from openpyxl import load_workbook
        from tests.test_db_seleccion_08c11 import make_db
        from db.reporte_excel import crear_reporte_excel
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.db'
            make_db(path, 77)
            with patch.dict('os.environ', {'SAMEE_DB_PATH': str(path)}):
                result = crear_reporte_excel('1000', '2200', '10|device|29|61')
            workbook = load_workbook(result, read_only=True, data_only=True)
            rows = list(workbook['Variables'].values)
            workbook.close()
            data = [r for r in rows[3:] if r[7] is not None]
            self.assertEqual(len(data), 3)
            self.assertTrue(all(str(r[5]) == '29' and r[7] == 61 for r in data))


if __name__ == '__main__':
    unittest.main()
