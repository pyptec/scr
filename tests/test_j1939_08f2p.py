"""Datos sintéticos: límites temporales, identidad y observaciones de sesión."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path

from j1939.evidence_store import EvidenceStore
from j1939.history import detail
from j1939.engine_detector import EngineState
from j1939.engine_store import RecordingBatch


def snapshot(stamp, dc, temperature, source=234):
    signals=[]
    for key,pgn,spn,unit,value,confidence in [
        ('dc_voltage_field_1',0xFEF7,None,'V',dc,'PROBABLE'),
        ('coolant_temperature',0xFEEE,110,'°C',temperature,'CONFIRMED')]:
        if value is not None:
            signals.append(dict(key=key,pgn=pgn,spn=spn,unit=unit,value=value,sourceAddress=source,
                                available=True,quality='GOOD',confidence=confidence,timestampUtc=stamp))
    return json.dumps(dict(kind='j1939_signal_snapshot_v2',evaluatedAtUtc=stamp,maxSampleAgeSeconds=5,signals=signals))


class SessionObservations(unittest.TestCase):
    def test_dc_only_snapshot_uses_existing_bounded_storage(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'fixture.sqlite'; store=EvidenceStore(path)
            store.migrate_evidence(create=True); store.migrate_observations()
            now=datetime(2031,1,1,tzinfo=timezone.utc); store.begin_run('g','e','writer',now)
            for n in range(2):
                batch=RecordingBatch(batch_id=f'b{n}',writer_id='writer',sequence=n+1,gateway_id='g',equipment_id='e',source_address=234,timestamp_utc=now,state=EngineState.STOPPED,last_confirmed_state=EngineState.STOPPED,evidence_ref=snapshot('2031-01-01T00:00:00Z',25,None))
                store.apply(batch)
            with closing(sqlite3.connect(path)) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM j1939_signal_observations').fetchone()[0],1)

    def test_samples_only_within_session_and_matching_source(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'fixture.sqlite'; store=EvidenceStore(path)
            store.migrate_evidence(create=True); store.migrate_observations()
            with closing(sqlite3.connect(path)) as c:
                c.execute("INSERT INTO j1939_engine_sessions(session_id,gateway_id,equipment_id,observed_from_utc,observed_until_utc,status,active,quality) VALUES('s','g','e','2031-01-01T10:00:00Z','2031-01-01T10:05:00Z','INDETERMINADA',0,'INCOMPLETE')")
                for n,(stamp,dc,temp,source) in enumerate([
                    ('2031-01-01T09:59:00Z',1,1,234),('2031-01-01T10:01:00Z',26,50,234),
                    ('2031-01-01T10:02:00Z',22,75,234),('2031-01-01T10:03:00Z',99,99,235),
                    ('2031-01-01T10:04:00Z',25,60,234),('2031-01-01T10:06:00Z',0,0,234)]):
                    c.execute('INSERT INTO j1939_signal_observations VALUES(?,?,?,?,?,?)',('g','e',stamp[:16],stamp,str(n),snapshot(stamp,dc,temp,source)))
                c.commit()
            result=detail(path,'s'); dc=result['dc_voltage_observations']; temp=result['coolant_observations']
            self.assertEqual([dc[x]['value'] for x in ('first','minimum','last')],[26,22,25])
            self.assertEqual([temp[x]['value'] for x in ('first_observed','maximum','last_observed')],[50,75,60])
            self.assertEqual(dc['minimum']['source_address'],234)
            self.assertIsNone(result['hourmeter_delta']); self.assertIsNone(result['start_event_id'])
            with closing(sqlite3.connect(path)) as c:
                rows=c.execute('SELECT minute_utc,evidence_ref FROM j1939_signal_observations WHERE minute_utc IN (?,?)',('2031-01-01T10:01','2031-01-01T10:02')).fetchall()
                for index,(minute,raw) in enumerate(rows):
                    obj=json.loads(raw); obj['signals'][0]['ecuName']=f'ECU-{index}'
                    c.execute('UPDATE j1939_signal_observations SET evidence_ref=? WHERE minute_utc=?',(json.dumps(obj),minute))
                c.commit()
            self.assertIsNone(detail(path,'s')['dc_voltage_observations']['first'])


if __name__=='__main__': unittest.main()
