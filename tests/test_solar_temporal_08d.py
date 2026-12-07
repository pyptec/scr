"""Aislamiento de la copia temporal con fuente SQLite sintética en WAL."""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import db.solar_consolidado as solar


class TemporalSQLite(unittest.TestCase):
    def test_wal_concurrencia_y_cierre_en_excepcion(self):
        with tempfile.TemporaryDirectory(prefix='samee_temporal_test_') as folder:
            path=Path(folder)/'fuente_sintetica.db'
            source=sqlite3.connect(path)
            self.assertEqual(source.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            source.executescript('CREATE TABLE dispositivos(device_id INTEGER PRIMARY KEY,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
            for d in (60,61):
                for t,v in ((1000,10),(1100,12)):
                    for unit in (61,100,104):
                        source.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)',(str(t),v,str(d),17,'device',unit))
            source.commit()
            branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
            original_connect=sqlite3.connect
            closed=[]
            class TrackedConnection(sqlite3.Connection):
                def close(self):
                    closed.append(True)
                    return super().close()
            def tracked_connect(name,*args,**kwargs):
                if name == '': kwargs['factory']=TrackedConnection
                return original_connect(name,*args,**kwargs)
            with patch.object(solar.sqlite3,'connect',side_effect=tracked_connect), patch.object(solar,'_agrupaciones_original',side_effect=RuntimeError('synthetic')):
                with self.assertRaises(RuntimeError): solar.agrupaciones(source,1000,1100,'dia',1100,branches)
            self.assertEqual(closed,[True])
            def read(_):
                c=original_connect(path)
                try: return solar.agrupaciones(c,1000,1100,'dia',1100,branches)
                finally: c.close()
            with ThreadPoolExecutor(max_workers=2) as executor:
                results=list(executor.map(read,range(2)))
            self.assertEqual(results[0],results[1])
            self.assertEqual(source.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(source.execute('SELECT COUNT(*) FROM mediciones_detalle').fetchone()[0],12)
            self.assertEqual({row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")},{'dispositivos','mediciones_detalle'})
            source.close()


if __name__=='__main__': unittest.main()
