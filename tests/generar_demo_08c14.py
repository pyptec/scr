"""Crea una base independiente de demostración; nunca reemplaza archivos existentes."""
import argparse, os, sqlite3, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--end', type=int, default=None, help='UTC final en segundos; predeterminado al minuto actual')
args = parser.parse_args()
target = args.output.resolve()
forbidden = {(ROOT/'data/samee100.db').resolve(), (ROOT/'data/integracion_08c10_v3.db').resolve()}
if target in forbidden:
    raise SystemExit('La ruta apunta a una base protegida')
fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
os.close(fd)
end = args.end if args.end is not None else int(time.time() // 60) * 60
start = end - 3600
conn = sqlite3.connect(target)
try:
    conn.executescript((ROOT/'db/schema.sql').read_text(encoding='utf-8'))
    conn.execute('CREATE TABLE samee_demo_metadata (marker TEXT NOT NULL)')
    conn.execute('INSERT INTO samee_demo_metadata VALUES (?)', ('SAMEE200_SIMULACION_08C14',))
    conn.execute("INSERT INTO gateways(gateway_id,nombre,tipo) VALUES(10,'SIMULACIÓN','DEMO')")
    conn.executemany("INSERT INTO dispositivos(device_id,gateway_id,nombre,tipo) VALUES(?,10,?,'SIMULADO')", [(29,'ME337-1 SIMULADO'),(30,'ME337-2 SIMULADO')])
    conn.executemany('INSERT INTO unidades(unit_id,name,simbol,description) VALUES(?,?,?,?)', [(61,'Potencia activa','kW','Potencia activa simulada'),(104,'Energía exportada','kWh','Contador simulado de exportación')])
    rows=[]
    for device in (29,30):
        for i in range(13):
            ts=start+i*300
            power=(5.0 if device==29 else 3.0)+(i%5)*0.3
            energy=(100 if device==29 else 200)+i*(0.45 if device==29 else 0.30)
            rows.extend([(str(ts),10,str(device),'device',61,power,'SIMULADO'),(str(ts),10,str(device),'device',104,energy,'SIMULADO')])
    conn.executemany('INSERT INTO mediciones_detalle(timestamp_utc,gateway_id,device_id,source_type,unit_id,valor,created_at) VALUES(?,?,?,?,?,?,?)', rows)
    conn.commit()
    assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
finally:
    conn.close()
print(f'Base sintética creada: {target}; intervalo UTC [{start}, {end}]; filas {len(rows)}')
