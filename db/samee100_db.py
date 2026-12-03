import sqlite3
import os
import json
import csv
from datetime import datetime, timezone
from pathlib import Path


DB_PATH = Path("data/samee100.db")
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
UNIDADES_CSV_PATH = Path(__file__).with_name("catalogos_unidades.csv")

def utc_now():
    return datetime.now(timezone.utc).isoformat()


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _db_selection():
    """La ruta explícita es exclusivamente de lectura; la predeterminada conserva escritura."""
    selected = os.environ.get("SAMEE_DB_PATH")
    if selected is not None and not selected.strip():
        raise ValueError("SAMEE_DB_PATH no puede estar vacía")
    path = Path(selected) if selected is not None else DB_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve(), selected is not None


def get_conn():
    """Abre la base común; una selección alternativa explícita nunca crea ni escribe."""
    path, read_only = _db_selection()
    if read_only:
        if not path.is_file():
            raise FileNotFoundError(f"Base SQLite alternativa inexistente: {path}")
        conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        if not read_only:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn
    except Exception:
        conn.close()
        raise

def asegurar_columnas_unidades(conn):
    """
    Asegura compatibilidad con bases antiguas donde la tabla unidades
    no tenía la columna description.
    """

    cur = conn.cursor()

    cur.execute("PRAGMA table_info(unidades)")
    columnas = [row["name"] for row in cur.fetchall()]

    if "description" not in columnas:
        cur.execute("""
        ALTER TABLE unidades
        ADD COLUMN description TEXT
        """)

        cur.execute("""
        UPDATE unidades
        SET description = name
        WHERE description IS NULL
           OR TRIM(description) = ''
        """)

        print("[SQLITE] Columna description agregada a tabla unidades.")


def cargar_unidades_desde_csv(conn):
    """
    Carga el catálogo de unidades desde:
        db/catalogos_unidades.csv

    Formato esperado:
        UnitId;Name;Simbol

    No borra datos existentes.
    Si una unidad ya existe, actualiza nombre, símbolo y descripción.
    """

    if not UNIDADES_CSV_PATH.exists():
        print(f"[SQLITE] No existe catálogo de unidades: {UNIDADES_CSV_PATH}")
        return

    cur = conn.cursor()

    with open(UNIDADES_CSV_PATH, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")

        for row in reader:
            try:
                unit_id = int(str(row.get("UnitId", "")).strip())
            except Exception:
                continue

            name = str(row.get("Name", "")).strip()
            simbol = str(row.get("Simbol", "")).strip()

            if not name:
                name = f"Unit {unit_id}"

            cur.execute("""
            INSERT INTO unidades (
                unit_id,
                name,
                simbol,
                description
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(unit_id) DO UPDATE SET
                name = excluded.name,
                simbol = excluded.simbol,
                description = excluded.description
            """, (
                unit_id,
                name,
                simbol,
                name
            ))


def cargar_catalogos_base(conn):
    """
    Carga catálogos base necesarios para operar.

    Importante:
    - Las unidades se cargan desde db/catalogos_unidades.csv.
    - Los gateways y dispositivos NO se queman aquí.
    - Los gateways/dispositivos se cargan dinámicamente desde los YAML.
    """

    cargar_unidades_desde_csv(conn)


def asegurar_catalogos_detalle(cur, gateway_id=None, device_id=None, unit_id=None):
    """
    Asegura las referencias antes de insertar en mediciones_detalle.

    Evita:
        FOREIGN KEY constraint failed

    Si llega una unidad nueva no incluida en el CSV, se crea como Unit <id>.
    Si llega un gateway nuevo, se crea automáticamente.
    Si llega un device nuevo, se crea automáticamente.
    """

    if gateway_id not in [None, "", "None"]:
        try:
            gateway_id_int = int(gateway_id)

            cur.execute("""
            INSERT OR IGNORE INTO gateways (
                gateway_id,
                nombre,
                tipo,
                ubicacion,
                cliente
            )
            VALUES (?, ?, ?, ?, ?)
            """, (
                gateway_id_int,
                f"Gateway {gateway_id_int}",
                "Gateway detectado automáticamente",
                "Sin ubicación",
                "Sin cliente"
            ))
        except Exception:
            pass

    if device_id not in [None, "", "None"]:
        try:
            device_id_int = int(device_id)

            cur.execute("""
            INSERT OR IGNORE INTO dispositivos (
                device_id,
                gateway_id,
                nombre,
                tipo,
                ubicacion
            )
            VALUES (?, ?, ?, ?, ?)
            """, (
                device_id_int,
                None,
                f"Device {device_id_int}",
                "Dispositivo detectado automáticamente",
                "Sin ubicación"
            ))
        except Exception:
            pass

    if unit_id not in [None, "", "None"]:
        try:
            unit_id_int = int(unit_id)

            cur.execute("""
            INSERT OR IGNORE INTO unidades (
                unit_id,
                name,
                simbol,
                description
            )
            VALUES (?, ?, ?, ?)
            """, (
                unit_id_int,
                f"Unit {unit_id_int}",
                "",
                "Unidad detectada automáticamente"
            ))
        except Exception:
            pass

def init_db():
    """
    Inicializa la base local.

    - Crea carpeta data/ si no existe.
    - Ejecuta schema.sql.
    - Aplica migraciones compatibles con bases antiguas.
    - Carga gateways, dispositivos y unidades desde catálogo CSV.
    """

    conn = get_conn()
    if _db_selection()[1]:
        try:
            conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
        finally:
            conn.close()
        return

    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn.executescript(schema_sql)

    asegurar_columnas_unidades(conn)

    cargar_catalogos_base(conn)

    conn.commit()
    conn.close()
    
def extraer_origen_item(item, device_id_respaldo=None):
    """
    Detecta el origen de una medición.

    Caso 1:
    Payload de gateway:
        {
            "t": "...",
            "i": 8,
            "v": [...],
            "u": [...]
        }

        gateway_id  = 8
        device_id   = None
        source_type = gateway

    Caso 2:
    Payload de dispositivo:
        {
            "t": "...",
            "g": 31,
            "v": [...],
            "u": [...]
        }

        gateway_id  = None
        device_id   = 31
        source_type = device

    El gateway de los dispositivos se resuelve después por JOIN
    usando la tabla dispositivos.
    """

    gateway_id = None
    device_id = None
    source_type = "unknown"

    if not isinstance(item, dict):
        return gateway_id, device_id, source_type

    if "i" in item:
        try:
            gateway_id = int(item.get("i"))
        except Exception:
            gateway_id = None

        device_id = None
        source_type = "gateway"

    elif "g" in item:
        try:
            device_id = str(item.get("g"))
        except Exception:
            device_id = None

        gateway_id = None
        source_type = "device"

    else:
        if device_id_respaldo not in [None, "", "None"]:
            device_id = str(device_id_respaldo)

        gateway_id = None
        source_type = "unknown"

    return gateway_id, device_id, source_type


def guardar_medicion(payload, device_id=None, sent_aws=0, *, encolar_aws=False, topic=None):
    if isinstance(payload, dict):
        payload_json = json.dumps(payload)
    else:
        payload_json = str(payload)

    timestamp_utc = utc_now()
    device_id_raw = device_id
    gateway_id_raw = None
    source_type_raw = "unknown"

    try:
        data = json.loads(payload_json)
        d = data.get("d", [])

        if d and isinstance(d[0], dict):
            item = d[0]
            timestamp_utc = item.get("t", timestamp_utc)

            gateway_id_raw, device_id_raw, source_type_raw = extraer_origen_item(
                item,
                device_id
            )

    except Exception:
        pass

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO mediciones (
        timestamp_utc,
        device_id,
        payload_json,
        sent_aws,
        created_at
    )
    VALUES (?, ?, ?, ?, ?)
    """, (
        timestamp_utc,
        device_id_raw,
        payload_json,
        int(sent_aws),
        utc_now()
    ))

    medicion_id = cur.lastrowid

    # Normalizar v[] y u[] en mediciones_detalle
    try:
        data = json.loads(payload_json)
        d = data.get("d", [])

        if d and isinstance(d[0], dict):
            item = d[0]

            timestamp_det = item.get("t", timestamp_utc)

            gateway_det, device_det, source_type = extraer_origen_item(
                item,
                device_id_raw
            )

            valores = item.get("v", [])
            unidades = item.get("u", [])

            for valor, unit_id in zip(valores, unidades):
                if valor in [None, "", "None"]:
                    continue

                try:
                    valor_float = float(valor)
                    unit_id_int = int(unit_id)
                except Exception:
                    continue

                asegurar_catalogos_detalle(
                    cur,
                    gateway_id=gateway_det,
                    device_id=device_det,
                    unit_id=unit_id_int
                )

                cur.execute("""
                INSERT INTO mediciones_detalle (
                    raw_id,
                    timestamp_utc,
                    gateway_id,
                    device_id,
                    source_type,
                    unit_id,
                    valor,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    medicion_id,
                    timestamp_det,
                    gateway_det,
                    device_det,
                    source_type,
                    unit_id_int,
                    valor_float,
                    utc_now()
                ))

    except Exception as e:
        print(f"[SQLITE] Error normalizando medicion detalle: {e}")

    if encolar_aws:
        if sent_aws:
            conn.rollback()
            conn.close()
            raise ValueError("Cannot enqueue a measurement marked as sent")
        try:
            cur.execute("""INSERT INTO aws_queue
                (medicion_id, topic, payload_json, status, attempts, created_at)
                VALUES (?, ?, ?, 'pending', 0, ?)""",
                (medicion_id, topic, payload_json, utc_now()))
        except Exception:
            conn.rollback()
            conn.close()
            raise
    conn.commit()
    conn.close()

    return medicion_id


def agregar_a_cola(payload, topic=None, medicion_id=None):
    
    if isinstance(payload, dict):
        payload_json = json.dumps(payload)
    else:
        payload_json = str(payload)

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    INSERT INTO aws_queue (
        medicion_id,
        topic,
        payload_json,
        status,
        attempts,
        created_at
    )
    VALUES (?, ?, ?, 'pending', 0, ?)
    """, (
        medicion_id,
        topic,
        payload_json,
        utc_now()
    ))

    queue_id = cur.lastrowid
    conn.commit()
    conn.close()

    return queue_id


def obtener_pendientes(limit=50):
    
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    SELECT *
    FROM aws_queue
    WHERE status = 'pending'
    ORDER BY id ASC
    LIMIT ?
    """, (limit,))

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return rows


def marcar_medicion_enviada(medicion_id):
    """Marca la aceptación local MQTT de una medición ya persistida."""
    conn = get_conn()
    try:
        conn.execute("UPDATE mediciones SET sent_aws = 1, sent_at = ? WHERE id = ?",
                     (utc_now(), medicion_id))
        conn.commit()
    finally:
        conn.close()


def marcar_enviado(queue_id, medicion_id=None):
    conn = get_conn()
    cur = conn.cursor()
    now = utc_now()

    cur.execute("""
    UPDATE aws_queue
    SET status = 'sent',
        sent_at = ?
    WHERE id = ?
    """, (now, queue_id))

    if medicion_id:
        cur.execute("""
        UPDATE mediciones
        SET sent_aws = 1,
            sent_at = ?
        WHERE id = ?
        """, (now, medicion_id))

    conn.commit()
    conn.close()


def marcar_error(queue_id, error):
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    UPDATE aws_queue
    SET attempts = attempts + 1,
        last_error = ?
    WHERE id = ?
    """, (str(error), queue_id))

    conn.commit()
    conn.close()
    
    
def contar_pendientes():
    """
    Cuenta eventos pendientes en la cola AWS.
    """

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    SELECT COUNT(*) AS total
    FROM aws_queue
    WHERE status = 'pending'
    """)

    row = cur.fetchone()
    conn.close()

    return row["total"] if row else 0


def resumen_cola_aws():
    """
    Retorna un resumen de la cola AWS agrupado por estado.
    Útil para diagnóstico, dashboard o logs.
    """

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    SELECT
        status,
        COUNT(*) AS total
    FROM aws_queue
    GROUP BY status
    ORDER BY status
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return rows


def obtener_pendientes_reintento(limit=50, max_attempts=20):
    """
    Obtiene eventos pendientes que todavía no superan el máximo
    de intentos permitidos.
    """

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    SELECT *
    FROM aws_queue
    WHERE status = 'pending'
      AND attempts < ?
    ORDER BY id ASC
    LIMIT ?
    """, (
        max_attempts,
        limit
    ))

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return rows


def descartar_eventos_agotados(max_attempts=20):
    """
    Marca como descartados los eventos que ya superaron el número
    máximo de intentos de envío.
    No los elimina, solo cambia el estado a discarded.
    """

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    UPDATE aws_queue
    SET status = 'discarded',
        last_error = COALESCE(last_error, 'Máximo número de intentos alcanzado')
    WHERE status = 'pending'
      AND attempts >= ?
    """, (
        max_attempts,
    ))

    afectados = cur.rowcount

    conn.commit()
    conn.close()

    return afectados


def recuperar_evento_descartado(queue_id):
    """Rearm one explicitly selected discarded queue entry without publishing it.

    The operator must inspect the entry and authorize this action. Its original
    payload, timestamp, measurement link and last error are left untouched.
    """
    if type(queue_id) is not int or queue_id <= 0:
        raise ValueError("queue_id must be a positive integer")
    conn = get_conn()
    try:
        cur = conn.execute("""UPDATE aws_queue SET status='pending', attempts=0
                           WHERE id=? AND status='discarded'""", (queue_id,))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def limpiar_enviados_antiguos(dias=7):
    """
    Elimina eventos enviados antiguos para evitar crecimiento excesivo
    de la base local.

    Por defecto elimina eventos con status='sent' enviados hace más de 7 días.
    """

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    DELETE FROM aws_queue
    WHERE status = 'sent'
      AND sent_at IS NOT NULL
      AND datetime(sent_at) < datetime('now', ?)
    """, (
        f'-{int(dias)} days',
    ))

    eliminados = cur.rowcount

    conn.commit()
    conn.close()

    return eliminados


def obtener_ultimo_error_cola():
    """
    Retorna el último error registrado en la cola AWS.
    """

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
    SELECT
        id,
        topic,
        attempts,
        last_error,
        created_at
    FROM aws_queue
    WHERE last_error IS NOT NULL
      AND TRIM(last_error) <> ''
    ORDER BY id DESC
    LIMIT 1
    """)

    row = cur.fetchone()
    conn.close()

    return dict(row) if row else None

def registrar_gateway_dispositivo_desde_config(config):
    """
    Registra o actualiza gateway y dispositivo desde configuración YAML.

    Reglas:
    - enabled: false no registra nada.
    - source_type: gateway registra solo gateway.
    - source_type: device registra gateway y device.
    - Si tiene i y source_type=gateway, NO crea dispositivo.
    """

    if not isinstance(config, dict):
        return

    enabled = config.get("enabled", True)
    if str(enabled).lower() in ["false", "0", "no", "off"]:
        return

    source_type = str(config.get("source_type", "")).lower().strip()

    gateway_cfg = config.get("gateway", {}) or {}
    device_cfg = config.get("device", {}) or {}

    gateway_id = (
        gateway_cfg.get("gateway_id")
        or config.get("gateway_id")
        or config.get("i")
    )

    # Regla principal:
    # Si es gateway, no crear dispositivo aunque exista id_device accidental.
    if source_type == "gateway":
        device_id = None
    else:
        device_id = (
            device_cfg.get("device_id")
            or config.get("id_device")
            or config.get("device_id")
        )

    conn = get_conn()
    cur = conn.cursor()

    try:
        gateway_id_int = None

        if gateway_id not in [None, "", "None"]:
            gateway_id_int = int(gateway_id)

            cur.execute("""
            INSERT INTO gateways (
                gateway_id,
                nombre,
                tipo,
                ubicacion,
                cliente
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(gateway_id) DO UPDATE SET
                nombre = excluded.nombre,
                tipo = excluded.tipo,
                ubicacion = excluded.ubicacion,
                cliente = excluded.cliente
            """, (
                gateway_id_int,
                gateway_cfg.get("nombre", f"Gateway {gateway_id_int}"),
                gateway_cfg.get("tipo", "Gateway"),
                gateway_cfg.get("ubicacion", ""),
                gateway_cfg.get("cliente", "")
            ))

        if device_id not in [None, "", "None"]:
            device_id_int = int(device_id)

            cur.execute("""
            INSERT INTO dispositivos (
                device_id,
                gateway_id,
                nombre,
                tipo,
                ubicacion
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(device_id) DO UPDATE SET
                gateway_id = excluded.gateway_id,
                nombre = excluded.nombre,
                tipo = excluded.tipo,
                ubicacion = excluded.ubicacion
            """, (
                device_id_int,
                gateway_id_int,
                device_cfg.get("nombre", f"Device {device_id_int}"),
                device_cfg.get("tipo", "Dispositivo"),
                device_cfg.get("ubicacion", "")
            ))

        conn.commit()

    except Exception as e:
        print(f"[SQLITE] Error registrando gateway/dispositivo desde YAML: {e}")

    finally:
        conn.close()