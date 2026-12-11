from flask import Flask, request
from db.kpi_solar import resumen_periodo
from db.kpi_solar import potencia_actual_kw
from db.samee100_db import get_conn, init_db
from flask import Flask, request, render_template
from pathlib import Path
from db.kpi_solar import energia_diaria_generada
from db.kpi_solar import reporte_kpi_energetico
from db.kpi_solar import rango_real_datos
from flask import send_file
from db.reporte_excel import crear_reporte_excel
import time
import sqlite3
from flask import jsonify
import os
from datetime import timedelta
from dotenv import load_dotenv
import util
import json
import re
import urllib.error
import urllib.request
import threading
import functools

_project_env = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_project_env)

BASE_DIR = Path(__file__).resolve().parent.parent

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static")
)

from api.ethernet_routes import ethernet, authorized as network_admin_authorized
app.config.update(
    SECRET_KEY=os.environ.get('SAMEE_NETWORK_SECRET_KEY'),
    NETWORK_ADMIN_USER=os.environ.get('SAMEE_NETWORK_ADMIN_USER'),
    NETWORK_ADMIN_PASSWORD_HASH=os.environ.get('SAMEE_NETWORK_ADMIN_PASSWORD_HASH'),
    NETWORK_ADMIN_RATE_DB=os.environ.get('SAMEE_NETWORK_ADMIN_RATE_DB'),
    SESSION_COOKIE_SECURE=False, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=15),
)
app.register_blueprint(ethernet)

# La demostración solo acepta una base marcada, seleccionada en modo lectura.
_demo_path = os.environ.get('SAMEE_DEMO_DB')
DEMO_MODE = bool(_demo_path)
if DEMO_MODE:
    _selected_path = os.environ.get('SAMEE_DB_PATH')
    if not _selected_path or Path(_selected_path).resolve() != Path(_demo_path).resolve():
        raise RuntimeError('Demostración requiere SAMEE_DB_PATH idéntico a SAMEE_DEMO_DB')
    _demo_conn = sqlite3.connect(Path(_demo_path).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        _marker = _demo_conn.execute('SELECT marker FROM samee_demo_metadata').fetchone()
        if not _marker or _marker[0] != 'SAMEE200_SIMULACION_08C14':
            raise RuntimeError('La base no está identificada como demostración')
    finally:
        _demo_conn.close()

init_db()

@app.route('/api/demo/j1939')
def api_demo_j1939():
    """Independent, explicitly selected synthetic database; never proxy to CAN."""
    if not DEMO_MODE:
        return jsonify({'error': 'Solo disponible en demostración'}), 404
    name = os.environ.get('SAMEE_J1939_DEMO_DB')
    if not name:
        return jsonify({'error': 'Base sintética J1939 no configurada'}), 503
    try:
        conn = sqlite3.connect(Path(name).resolve().as_uri() + '?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        try:
            marker = conn.execute('SELECT kind FROM j1939_demo_marker').fetchone()
            if not marker or marker['kind'] != 'SYNTHETIC_08C16':
                raise ValueError('missing demo marker')
            events = [dict(r) for r in conn.execute('SELECT timestamp_utc,event_type,rpm,evidence_quality FROM j1939_engine_events ORDER BY timestamp_utc LIMIT 500')]
            sessions = [dict(r) for r in conn.execute('SELECT started_at_utc,ended_at_utc,status,duration_seconds,quality FROM j1939_engine_sessions ORDER BY observed_from_utc LIMIT 200')]
            samples = [dict(r) for r in conn.execute('SELECT timestamp_utc,rpm FROM j1939_demo_rpm WHERE origin = ? ORDER BY timestamp_utc LIMIT 1000', ('SYNTHETIC',))]
            has_electrical = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='j1939_demo_electrical'").fetchone()
            electrical = [dict(r) for r in conn.execute('SELECT * FROM j1939_demo_electrical WHERE origin = ? ORDER BY timestamp_utc LIMIT 1000', ('SYNTHETIC_FIXTURE',))] if has_electrical else []
        finally:
            conn.close()
    except (OSError, sqlite3.Error, ValueError):
        return jsonify({'error': 'Base sintética J1939 no válida'}), 503
    return jsonify({'mode': 'SYNTHETIC_08C16', 'events': events, 'sessions': sessions, 'samples': samples, 'electrical': electrical})

@app.route('/api/demo/j1939/maintenance')
def api_demo_j1939_maintenance():
    if not DEMO_MODE:
        return jsonify({'error': 'Solo disponible en demostración'}), 404
    name = os.environ.get('SAMEE_J1939_DEMO_DB')
    if not name:
        return jsonify({'error': 'Base sintética J1939 no configurada'}), 503
    try:
        path = Path(name).resolve()
        conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        try:
            marker = conn.execute('SELECT kind FROM j1939_demo_marker').fetchone()
            if not marker or marker[0] != 'SYNTHETIC_08C16':
                raise ValueError('missing marker')
        finally:
            conn.close()
        from j1939.history import maintenance
        result = maintenance(path, request.args.get('from'), request.args.get('to'))
        result['mode'] = 'SYNTHETIC_08C16'
        return jsonify(result)
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except (OSError, sqlite3.Error):
        return jsonify({'error': 'Base sintética J1939 no válida'}), 503

@app.before_request
def _demo_safety():
    if not DEMO_MODE:
        return None
    if request.method not in ('GET', 'HEAD', 'OPTIONS') or request.path.startswith('/api/j1939/'):
        return jsonify({'error': 'No disponible en demostración'}), 403
    if request.path == '/api/estado':
        return jsonify({'gateway': 'SIMULACIÓN', 'estado_datos': 'SIN DATOS', 'estado_medidor_principal': 'SIN DATOS'})
    if request.path == '/api/config_dashboard':
        return jsonify({'gateway_id': 10, 'device_id': '29', 'source_type': 'device', 'medidor_nombre': 'ME337-1 SIMULADO', 'gateway_nombre': 'SIMULACIÓN'})
    return None


# J1939 es un proceso separado. Este bloque solo hace proxy a localhost y no
# inicia hilos, abre puertos seriales ni toca SQLite.
J1939_CAPTURE_ID = re.compile(r"^j1939_capture_\d{8}_\d{6}Z$")


def _j1939_enabled():
    return os.getenv("J1939_ENABLED", "false").strip().lower() in {"1", "true", "yes", "si", "on"}


def _j1939_proxy(path, method="GET", body=None):
    if not _j1939_enabled():
        return jsonify({"enabled": False, "error": "J1939_DISABLED"}), 503
    port = int(os.getenv("J1939_LOCAL_API_PORT", "8765"))
    data = json.dumps(body or {}).encode("utf-8") if method == "POST" else None
    request_local = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request_local, timeout=3) as response:
            return jsonify(json.loads(response.read().decode("utf-8"))), response.status
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {"error": "J1939_SERVICE_ERROR"}
        return jsonify(payload), exc.code
    except (OSError, ValueError) as exc:
        return jsonify({"enabled": True, "error": "J1939_SERVICE_UNAVAILABLE", "detail": str(exc)}), 503


@app.route("/api/j1939/engine/<path:resource>")
def api_j1939_engine(resource):
    if resource not in {"latest", "sessions", "maintenance"} and not re.fullmatch(r"(?:sessions|evidence)/[A-Za-z0-9:_-]{1,160}", resource) and not re.fullmatch(r"evidence/[A-Za-z0-9:_-]{1,160}/[A-Za-z0-9:_-]{1,160}/verify", resource):
        return jsonify({"error": "NOT_FOUND"}), 404
    query = request.query_string.decode("ascii", errors="ignore")
    return _j1939_proxy("/api/j1939/engine/" + resource + ("?" + query if query else ""))


@app.route("/api/j1939/status")
def api_j1939_status():
    return _j1939_proxy("/api/j1939/status")


@app.route("/api/j1939/signals")
def api_j1939_signals():
    return _j1939_proxy("/api/j1939/signals")


@app.route("/api/j1939/signals/<key>")
def api_j1939_signal(key):
    if not re.fullmatch(r"[a-z0-9_]{1,80}", key):
        return jsonify({"error": "SIGNAL_NOT_FOUND"}), 404
    return _j1939_proxy(f"/api/j1939/signals/{key}")


@app.route("/api/j1939/frames/recent")
def api_j1939_frames_recent():
    return _j1939_proxy("/api/j1939/frames/recent")


@app.route("/api/j1939/capture/status")
def api_j1939_capture_status():
    return _j1939_proxy("/api/j1939/capture/status")


@app.route("/api/j1939/captures")
def api_j1939_captures():
    return _j1939_proxy("/api/j1939/captures")


@app.route("/api/j1939/capture/<action>", methods=["POST"])
def api_j1939_capture_action(action):
    if action not in {"start", "stop", "marker"}:
        return jsonify({"error": "NOT_FOUND"}), 404
    body = request.get_json(silent=True) or {}
    return _j1939_proxy(f"/api/j1939/capture/{action}", "POST", body)


@app.route("/api/j1939/captures/<capture_id>/download")
def api_j1939_capture_download(capture_id):
    if not _j1939_enabled():
        return jsonify({"error": "J1939_DISABLED"}), 503
    if not J1939_CAPTURE_ID.fullmatch(capture_id):
        return jsonify({"error": "CAPTURE_NOT_FOUND"}), 404
    base = BASE_DIR / os.getenv("J1939_CAPTURE_DIR", "data/j1939_captures")
    target = base / f"{capture_id}.txt"
    if not target.is_file():
        return jsonify({"error": "CAPTURE_NOT_FOUND"}), 404
    return send_file(target, as_attachment=True, download_name=target.name, mimetype="text/plain")


def obtener_config_dashboard_desde_yml():
    """
    Lee la configuración activa del dashboard desde el YAML indicado en .env.

    .env:
        DASHBOARD_MEDIDOR_CONFIG=CFG_EASTRON

    Luego usa:
        CFG_EASTRON=/ruta/eastronSDm630.yml
        CFG_EASTRON_SECTION=samee100

    El YAML debe traer:
        gateway:
          gateway_id: 10
          nombre: SAMEE100-PANELES

        device:
          device_id: 39
          nombre: Eastron SDM630
    """

    cfg_name = os.getenv("DASHBOARD_MEDIDOR_CONFIG", "CFG_EASTRON" if os.getenv("MEDIDOR_ACTIVO", "meatrol").lower() == "eastron" else "CFG_MEATROL1").strip()

    cfg_path = os.getenv(cfg_name)
    cfg_section = os.getenv(f"{cfg_name}_SECTION")

    if not cfg_path or not cfg_section:
        return {
            "gateway_id": None,
            "device_id": "",
            "source_type": "device",
            "medidor_nombre": "Medidor principal",
            "gateway_nombre": "Gateway",
            "cliente": "",
            "ubicacion": "",
            "config_origen": cfg_name,
            "error": f"Config incompleta: {cfg_name}={cfg_path}, {cfg_name}_SECTION={cfg_section}"
        }

    try:
        config = util.cargar_configuracion(cfg_path, cfg_section)

        if not isinstance(config, dict):
            raise ValueError(f"Config YAML inválida: {cfg_path} / {cfg_section}")

        gateway_cfg = config.get("gateway", {}) or {}
        device_cfg = config.get("device", {}) or {}

        source_type = str(config.get("source_type", "device")).lower().strip()

        gateway_id = (
            gateway_cfg.get("gateway_id")
            or config.get("gateway_id")
            or config.get("i")
        )

        device_id = None

        if source_type != "gateway":
            device_id = (
                device_cfg.get("device_id")
                or config.get("id_device")
                or config.get("device_id")
            )

        return {
            "gateway_id": int(gateway_id) if gateway_id not in [None, "", "None"] else None,
            "device_id": str(device_id) if device_id not in [None, "", "None"] else "",
            "source_type": source_type,
            "medidor_nombre": device_cfg.get("nombre", config.get("device_name", "Medidor principal")),
            "gateway_nombre": gateway_cfg.get("nombre", f"Gateway {gateway_id}"),
            "cliente": gateway_cfg.get("cliente", ""),
            "ubicacion": device_cfg.get("ubicacion", gateway_cfg.get("ubicacion", "")),
            "config_origen": cfg_name,
            "cfg_path": cfg_path,
            "cfg_section": cfg_section
        }

    except Exception as e:
        return {
            "gateway_id": None,
            "device_id": "",
            "source_type": "device",
            "medidor_nombre": "Medidor principal",
            "gateway_nombre": "Gateway",
            "cliente": "",
            "ubicacion": "",
            "config_origen": cfg_name,
            "cfg_path": cfg_path,
            "cfg_section": cfg_section,
            "error": str(e)
        }



@app.route("/api/variable/<int:unit_id>")
def api_variable(unit_id):
    fecha_inicio = request.args.get("inicio", "0")
    fecha_fin = request.args.get("fin", "9999999999")
    limite = int(request.args.get("limite", 500))

    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            timestamp_utc,
            device_id,
            nombre,
            unit_id,
            name,
            simbol,
            valor
        FROM vw_mediciones
        WHERE unit_id = ?
          AND timestamp_utc >= ?
          AND timestamp_utc <= ?
        ORDER BY timestamp_utc ASC
        LIMIT ?
    """, (
        unit_id,
        fecha_inicio,
        fecha_fin,
        limite
    ))

    datos = [dict(r) for r in cur.fetchall()]
    conn.close()

    return {
        "unit_id": unit_id,
        "total": len(datos),
        "datos": datos
    }

@app.route("/api/dashboard")
def api_dashboard():
    """
    KPIs principales del dashboard.

    Correcciones:
    - Energía importada/exportada se calcula como delta del acumulado.
    - Potencia se convierte de W a kW.
    - Se filtra por gateway usando COALESCE(md.gateway_id, d.gateway_id).
    """

    inicio = request.args.get("inicio", type=int)
    fin = request.args.get("fin", type=int)

    if not inicio:
        inicio = 0

    if not fin:
        fin = int(time.time())

    cfg_dashboard = obtener_config_dashboard_desde_yml()

    gateway_id = cfg_dashboard.get("gateway_id")
    device_id = str(cfg_dashboard.get("device_id") or "")
    source_type = cfg_dashboard.get("source_type", "device")

    tarifa_kwh = float(os.getenv("TARIFA_KWH", "950"))
    factor_co2 = float(os.getenv("FACTOR_CO2_KG_KWH", "0.164"))

    conn = get_conn()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    try:
        if gateway_id is None or not device_id:
            return jsonify({
                "potencia_actual_kw": None,
                "generacion_kwh": None,
                "consumo_kwh": None,
                "ahorro_cop": None,
                "co2_evitado_kg": None,
                "error": "No hay gateway_id/device_id configurado para dashboard"
            })

        # unit_id 61 = potencia activa total.
        # En este medidor el valor viene en W, por eso se divide entre 1000.
        potencia_w = obtener_ultimo_valor_periodo(
            cur=cur,
            unit_id=61,
            inicio=inicio,
            fin=fin,
            gateway_id=gateway_id,
            device_id=device_id,
            source_type=source_type
        )

        potencia_actual_kw = None

        if potencia_w is not None:
            potencia_actual_kw = round(potencia_w / 1000.0, 3)

        # unit_id 100 = energía importada acumulada
        consumo_kwh = calcular_delta_acumulado(
            cur=cur,
            unit_id=100,
            inicio=inicio,
            fin=fin,
            gateway_id=gateway_id,
            device_id=device_id,
            source_type=source_type
        )

        # unit_id 104 = energía exportada/generada acumulada
        generacion_kwh = calcular_delta_acumulado(
            cur=cur,
            unit_id=104,
            inicio=inicio,
            fin=fin,
            gateway_id=gateway_id,
            device_id=device_id,
            source_type=source_type
        )

        ahorro_cop = round(generacion_kwh * tarifa_kwh, 0) if generacion_kwh is not None else None
        co2_evitado_kg = round(generacion_kwh * factor_co2, 2) if generacion_kwh is not None else None

        conn.close()

        return jsonify({
            "potencia_actual_kw": potencia_actual_kw,
            "generacion_kwh": generacion_kwh,
            "consumo_kwh": consumo_kwh,
            "ahorro_cop": ahorro_cop,
            "co2_evitado_kg": co2_evitado_kg,
            "tarifa_kwh": tarifa_kwh,
            "factor_co2_kg_kwh": factor_co2,
            "gateway_id": gateway_id,
            "device_id": device_id,
            "source_type": source_type,
            "inicio": inicio,
            "fin": fin
        })

    except Exception as e:
        conn.close()

        return jsonify({
            "error": str(e),
            "potencia_actual_kw": None,
            "generacion_kwh": None,
            "consumo_kwh": None,
            "ahorro_cop": None,
            "co2_evitado_kg": None
        }), 500
        
@app.route("/")
def home():

    return {
        "nombre": "SAMEE100 Solar",
        "estado": "online"
    }


@app.route("/api/resumen")
def api_resumen():

    return resumen_periodo(
        "0",
        "9999999999"
    )

@app.route("/api/potencia")
def api_potencia():

    from db.kpi_solar import potencia_actual_kw

    return {
        "potencia_kw": potencia_actual_kw()
    }
    
@app.route("/api/serie/<int:unit_id>")
def api_serie(unit_id):
    inicio = request.args.get("inicio", "0")
    fin = request.args.get("fin", "9999999999")
    limite = int(request.args.get("limite", "500"))

    gateway_id = request.args.get("gateway_id")
    device_id = request.args.get("device_id")
    source_type = request.args.get("source_type")

    conn = get_conn()
    cur = conn.cursor()

    where = """
        md.unit_id = ?
        AND md.timestamp_utc >= ?
        AND md.timestamp_utc <= ?
    """

    params = [
        unit_id,
        inicio,
        fin
    ]

    if source_type:
        where += """
            AND (
                md.source_type = ?
                OR (
                    md.source_type IS NULL
                    AND ? = 'device'
                    AND md.device_id IS NOT NULL
                    AND TRIM(md.device_id) <> ''
                )
            )
        """
        params.extend([source_type, source_type])

    if gateway_id:
        where += """
            AND COALESCE(md.gateway_id, d.gateway_id) = ?
        """
        params.append(int(gateway_id))

    if device_id and device_id not in ["null", "None", ""]:
        where += """
            AND TRIM(md.device_id) = ?
        """
        params.append(str(device_id))

    if source_type == "gateway":
        where += """
            AND (md.device_id IS NULL OR TRIM(md.device_id) = '')
        """

    cur.execute(f"""
        SELECT
            md.timestamp_utc,
            md.valor,
            md.unit_id,
            COALESCE(md.gateway_id, d.gateway_id) AS gateway_id,
            g.nombre AS gateway,
            md.source_type,
            NULLIF(TRIM(md.device_id), '') AS device_id,
            d.nombre AS dispositivo,
            u.name AS variable,
            u.simbol AS simbolo
        FROM mediciones_detalle md
        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
        LEFT JOIN gateways g
            ON COALESCE(md.gateway_id, d.gateway_id) = g.gateway_id
        LEFT JOIN unidades u
            ON md.unit_id = u.unit_id
        WHERE {where}
        ORDER BY md.timestamp_utc ASC
        LIMIT ?
    """, params + [limite])

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return {
        "total": len(rows),
        "serie": rows
    }
@app.route("/dashboard")
@app.route("/dashboard/<section>")
def dashboard(section="resumen"):
    from flask import abort
    if section not in {"resumen", "detalle", "economico", "calidad", "reportes", "grupos"}:
        abort(404)
    from db.solar_economico import tarifa, MAX_TARIFF, MAX_CENTS
    rate, _ = tarifa()
    demo_range = None
    if DEMO_MODE:
        conn = get_conn()
        try:
            row = conn.execute('SELECT MIN(CAST(timestamp_utc AS INTEGER)), MAX(CAST(timestamp_utc AS INTEGER)) FROM mediciones_detalle').fetchone()
            if row and row[0] is not None and row[1] is not None:
                demo_range = (row[0], row[1])
        finally:
            conn.close()
    return render_template("dashboard.html", network_admin=network_admin_authorized(), j1939_enabled=(_j1939_enabled() and not DEMO_MODE), demo_mode=DEMO_MODE, demo_range=demo_range, tarifa_solar=str(rate), tarifa_max=str(MAX_TARIFF), limite_centavos=str(MAX_CENTS))

@app.route("/api/energia/dia")
def api_energia_dia():
    """
    Generación diaria calculada desde el contador acumulado unit_id 104.

    Corrección:
    - No usa MAX - MIN directo.
    - No usa acumulado bruto.
    - Usa calcular_delta_acumulado(), que suma incrementos válidos
      y descarta saltos anómalos.
    """

    inicio = request.args.get("inicio", type=int)
    fin = request.args.get("fin", type=int)
    limite = request.args.get("limite", default=30, type=int)

    if not inicio:
        inicio = 0

    if not fin:
        fin = int(time.time())

    cfg_dashboard = obtener_config_dashboard_desde_yml()

    gateway_id = cfg_dashboard.get("gateway_id")
    device_id = str(cfg_dashboard.get("device_id") or "")
    source_type = cfg_dashboard.get("source_type", "device")

    if gateway_id is None or not device_id:
        return jsonify({
            "unit_id": 104,
            "total": 0,
            "datos": [],
            "error": "No hay gateway_id/device_id configurado para dashboard"
        })

    conn = get_conn()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    try:
        # Obtener días reales con datos dentro del rango consultado.
        cur.execute("""
            SELECT DISTINCT
                date(datetime(CAST(md.timestamp_utc AS INTEGER), 'unixepoch', '-5 hours')) AS dia
            FROM mediciones_detalle md
            LEFT JOIN dispositivos d
                ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
            WHERE md.unit_id = 104
              AND COALESCE(md.gateway_id, d.gateway_id) = ?
              AND md.source_type = ?
              AND TRIM(md.device_id) = ?
              AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
            ORDER BY dia DESC
            LIMIT ?
        """, (
            int(gateway_id),
            str(source_type),
            str(device_id),
            int(inicio),
            int(fin),
            int(limite)
        ))

        dias = [row["dia"] for row in cur.fetchall()]
        dias = list(reversed(dias))

        datos = []

        tz_colombia = timezone(timedelta(hours=-5))

        for dia in dias:
            inicio_dia_col = datetime.fromisoformat(
                f"{dia}T00:00:00"
            ).replace(tzinfo=tz_colombia)

            fin_dia_col = datetime.fromisoformat(
                f"{dia}T23:59:59"
            ).replace(tzinfo=tz_colombia)

            inicio_dia_utc = int(
                inicio_dia_col.astimezone(timezone.utc).timestamp()
            )

            fin_dia_utc = int(
                fin_dia_col.astimezone(timezone.utc).timestamp()
            )

            # Recortar contra el rango solicitado por el usuario.
            inicio_periodo = max(inicio_dia_utc, int(inicio))
            fin_periodo = min(fin_dia_utc, int(fin))

            kwh = calcular_delta_acumulado(
                cur=cur,
                unit_id=104,
                inicio=inicio_periodo,
                fin=fin_periodo,
                gateway_id=gateway_id,
                device_id=device_id,
                source_type=source_type
            )

            datos.append({
                "dia": dia,
                "kwh": round(kwh, 3) if kwh is not None else None,
                "inicio": inicio_periodo,
                "fin": fin_periodo
            })

        conn.close()

        return jsonify({
            "unit_id": 104,
            "gateway_id": gateway_id,
            "device_id": device_id,
            "source_type": source_type,
            "total": len(datos),
            "datos": datos
        })

    except Exception as e:
        conn.close()

        return jsonify({
            "unit_id": 104,
            "total": 0,
            "datos": [],
            "error": str(e)
        }), 500
   
@app.route("/api/series")
def api_series():
    ids = request.args.get("ids", "")
    fecha_inicio = request.args.get("inicio", "0")
    fecha_fin = request.args.get("fin", "9999999999")
    limite = int(request.args.get("limite", 1000))

    gateway_id = request.args.get("gateway_id")
    device_id = request.args.get("device_id")
    source_type = request.args.get("source_type")

    unit_ids = [
        int(x.strip())
        for x in ids.split(",")
        if x.strip().isdigit()
    ]

    conn = get_conn()
    cur = conn.cursor()

    resultado = {}

    for unit_id in unit_ids:
        where = """
            md.unit_id = ?
            AND md.timestamp_utc >= ?
            AND md.timestamp_utc <= ?
        """

        params = [
            unit_id,
            fecha_inicio,
            fecha_fin
        ]

        if gateway_id:
            where += """
                AND COALESCE(md.gateway_id, d.gateway_id) = ?
            """
            params.append(int(gateway_id))

        if source_type:
            where += """
                AND (
                    md.source_type = ?
                    OR (
                        md.source_type IS NULL
                        AND ? = 'device'
                        AND md.device_id IS NOT NULL
                        AND TRIM(md.device_id) <> ''
                    )
                )
            """
            params.extend([source_type, source_type])

        if device_id and device_id not in ["null", "None", ""]:
            where += """
                AND TRIM(md.device_id) = ?
            """
            params.append(str(device_id))

        if source_type == "gateway":
            where += """
                AND (md.device_id IS NULL OR TRIM(md.device_id) = '')
            """

        cur.execute(f"""
            SELECT
                md.timestamp_utc,
                md.valor,
                md.unit_id,
                COALESCE(md.gateway_id, d.gateway_id) AS gateway_id,
                g.nombre AS gateway,
                md.source_type,
                NULLIF(TRIM(md.device_id), '') AS device_id,
                d.nombre AS dispositivo,
                u.name AS variable,
                u.simbol AS simbolo
            FROM mediciones_detalle md
            LEFT JOIN dispositivos d
                ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
            LEFT JOIN gateways g
                ON COALESCE(md.gateway_id, d.gateway_id) = g.gateway_id
            LEFT JOIN unidades u
                ON md.unit_id = u.unit_id
            WHERE {where}
            ORDER BY md.timestamp_utc ASC
            LIMIT ?
        """, params + [limite])

        rows = [dict(r) for r in cur.fetchall()]
        resultado[str(unit_id)] = rows

    conn.close()

    return {
        "unit_ids": unit_ids,
        "series": resultado
    }

@app.route("/api/variables")
def api_variables():
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
        SELECT DISTINCT
            COALESCE(md.gateway_id, d.gateway_id) AS gateway_id,
            g.nombre AS gateway,
            g.cliente AS cliente,

            CASE
                WHEN md.source_type IS NOT NULL AND TRIM(md.source_type) <> ''
                    THEN md.source_type
                WHEN md.gateway_id IS NOT NULL
                     AND (md.device_id IS NULL OR TRIM(md.device_id) = '')
                    THEN 'gateway'
                WHEN md.device_id IS NOT NULL
                     AND TRIM(md.device_id) <> ''
                    THEN 'device'
                ELSE 'unknown'
            END AS source_type,

            NULLIF(TRIM(md.device_id), '') AS device_id,
            d.nombre AS dispositivo,
            d.tipo AS tipo_dispositivo,
            d.ubicacion AS ubicacion_dispositivo,

            md.unit_id,
            u.name AS variable,
            u.simbol AS simbolo

        FROM (SELECT DISTINCT gateway_id, source_type, device_id, unit_id
              FROM mediciones_detalle) md

        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id

        LEFT JOIN gateways g
            ON COALESCE(md.gateway_id, d.gateway_id) = g.gateway_id

        LEFT JOIN unidades u
            ON md.unit_id = u.unit_id

        ORDER BY
            COALESCE(md.gateway_id, d.gateway_id) ASC,
            source_type ASC,
            CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) ASC,
            md.unit_id ASC
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return {
        "total": len(rows),
        "variables": rows
    }
 
@app.route("/api/ultimos")
def api_ultimos():
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            COALESCE(md.gateway_id, d.gateway_id) AS gateway_id,
            g.nombre AS gateway,
            g.cliente AS cliente,

            CASE
                WHEN md.source_type IS NOT NULL AND TRIM(md.source_type) <> ''
                    THEN md.source_type
                WHEN md.gateway_id IS NOT NULL
                     AND (md.device_id IS NULL OR TRIM(md.device_id) = '')
                    THEN 'gateway'
                WHEN md.device_id IS NOT NULL
                     AND TRIM(md.device_id) <> ''
                    THEN 'device'
                ELSE 'unknown'
            END AS source_type,

            NULLIF(TRIM(md.device_id), '') AS device_id,
            d.nombre AS dispositivo,
            d.tipo AS tipo_dispositivo,
            d.ubicacion AS ubicacion_dispositivo,

            md.unit_id,
            u.name AS variable,
            u.simbol,
            md.valor,
            md.timestamp_utc

        FROM mediciones_detalle md

        INNER JOIN (
            SELECT
                COALESCE(md2.gateway_id, d2.gateway_id) AS gateway_id_resuelto,

                CASE
                    WHEN md2.source_type IS NOT NULL AND TRIM(md2.source_type) <> ''
                        THEN md2.source_type
                    WHEN md2.gateway_id IS NOT NULL
                         AND (md2.device_id IS NULL OR TRIM(md2.device_id) = '')
                        THEN 'gateway'
                    WHEN md2.device_id IS NOT NULL
                         AND TRIM(md2.device_id) <> ''
                        THEN 'device'
                    ELSE 'unknown'
                END AS source_type_resuelto,

                NULLIF(TRIM(md2.device_id), '') AS device_id_resuelto,
                md2.unit_id,
                MAX(md2.id) AS max_id

            FROM mediciones_detalle md2

            LEFT JOIN dispositivos d2
                ON CAST(NULLIF(TRIM(md2.device_id), '') AS INTEGER) = d2.device_id

            GROUP BY
                COALESCE(md2.gateway_id, d2.gateway_id),
                source_type_resuelto,
                NULLIF(TRIM(md2.device_id), ''),
                md2.unit_id
        ) ult
            ON md.id = ult.max_id

        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id

        LEFT JOIN gateways g
            ON COALESCE(md.gateway_id, d.gateway_id) = g.gateway_id

        LEFT JOIN unidades u
            ON md.unit_id = u.unit_id

        ORDER BY
            COALESCE(md.gateway_id, d.gateway_id) ASC,
            source_type ASC,
            CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) ASC,
            md.unit_id ASC
    """)

    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    return {
        "total": len(rows),
        "datos": rows
    }
@app.route("/api/reporte/kpi")
def api_reporte_kpi():
    fecha_inicio = request.args.get("inicio", "0")
    fecha_fin = request.args.get("fin", "9999999999")

    data = reporte_kpi_energetico(fecha_inicio, fecha_fin)
    rango_real = rango_real_datos(fecha_inicio, fecha_fin)

    inicio_real = rango_real.get("inicio_real")
    fin_real = rango_real.get("fin_real")

    data["periodo"] = {
        "inicio_consulta_utc": fecha_inicio,
        "fin_consulta_utc": fecha_fin,

        "inicio_real_utc": inicio_real,
        "fin_real_utc": fin_real,

        "inicio_colombia": convertir_utc_a_colombia(inicio_real),
        "fin_colombia": convertir_utc_a_colombia(fin_real)
    }

    return data
     
from datetime import datetime, timezone, timedelta

def convertir_utc_a_colombia(timestamp_utc):
    try:
        if timestamp_utc is None:
            return ""

        if str(timestamp_utc).isdigit():
            dt_utc = datetime.fromtimestamp(
                int(timestamp_utc),
                tz=timezone.utc
            )
        else:
            texto = str(timestamp_utc).replace("Z", "+00:00")
            dt_utc = datetime.fromisoformat(texto)

            if dt_utc.tzinfo is None:
                dt_utc = dt_utc.replace(tzinfo=timezone.utc)

        dt_col = dt_utc.astimezone(
            timezone(timedelta(hours=-5))
        )

        return dt_col.strftime("%Y-%m-%d %H:%M:%S")

    except Exception:
        return ""
 
@app.route("/api/reporte/excel")
def api_reporte_excel():
    fecha_inicio = request.args.get("inicio", "0")
    fecha_fin = request.args.get("fin", "9999999999")
    variables = request.args.get("variables", "61,104,100")

    output = crear_reporte_excel(
        fecha_inicio,
        fecha_fin,
        variables
    )

    nombre_archivo = f"samee100_reporte_{fecha_inicio}_{fecha_fin}.xlsx"

    return send_file(
        output,
        as_attachment=True,
        download_name=nombre_archivo,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )   
 
@app.route("/api/estado")
def api_estado():
    conn = get_conn()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    ahora = int(time.time())

    cfg_dashboard = obtener_config_dashboard_desde_yml()

    gateway_activo = cfg_dashboard.get("gateway_id")
    device_principal = str(cfg_dashboard.get("device_id") or "")
    source_type_principal = cfg_dashboard.get("source_type", "device")
    nombre_medidor_principal = cfg_dashboard.get("medidor_nombre", "Medidor principal")

    estado = {
        "timestamp_actual": ahora,
        "db": "OK",

        "config_dashboard": cfg_dashboard,

        "gateway_id": gateway_activo,
        "gateway": cfg_dashboard.get("gateway_nombre"),
        "cliente": cfg_dashboard.get("cliente"),

        "medidor_principal_id": device_principal,
        "medidor_principal_nombre": nombre_medidor_principal,
        "medidor_principal_source_type": source_type_principal,

        "ultima_medicion_utc": None,
        "ultima_medicion_colombia": None,
        "edad_segundos": None,
        "estado_datos": "SIN DATOS",

        "ram": None,
        "cpu": None,
        "ip_usb0": None,
        "ip_ethernet": None,
        "connected_meter": None,

        "ultimo_dato_medidor_principal": None,
        "edad_medidor_principal_segundos": None,
        "estado_medidor_principal": "SIN DATOS",

        # Alias temporales para compatibilidad con dashboard.js viejo
        "ultimo_dato_medidor_31": None,
        "edad_medidor_31_segundos": None,
        "estado_medidor_31": "SIN DATOS",

        "total_gateways": 0,
        "total_dispositivos": 0,
        "total_variables": 0
    }

    try:
        # Datos del gateway activo, leído desde YAML
        if gateway_activo is not None:
            cur.execute("""
                SELECT gateway_id, nombre, cliente
                FROM gateways
                WHERE gateway_id = ?
                LIMIT 1
            """, (gateway_activo,))

            row = cur.fetchone()
            if row:
                estado["gateway_id"] = row["gateway_id"]
                estado["gateway"] = row["nombre"]
                estado["cliente"] = row["cliente"]

        # Conteos generales
        cur.execute("SELECT COUNT(*) AS total FROM gateways")
        estado["total_gateways"] = cur.fetchone()["total"]

        cur.execute("SELECT COUNT(*) AS total FROM dispositivos")
        estado["total_dispositivos"] = cur.fetchone()["total"]

        cur.execute("SELECT COUNT(*) AS total FROM unidades")
        estado["total_variables"] = cur.fetchone()["total"]

        # Última medición general
        cur.execute("""
            SELECT MAX(CAST(timestamp_utc AS INTEGER)) AS ts
            FROM mediciones_detalle
        """)

        row = cur.fetchone()
        ts = row["ts"] if row else None

        if ts:
            ts = int(ts)
            estado["ultima_medicion_utc"] = ts
            estado["ultima_medicion_colombia"] = convertir_utc_a_colombia(ts)
            estado["edad_segundos"] = ahora - ts

            if estado["edad_segundos"] <= 900:
                estado["estado_datos"] = "OK"
            else:
                estado["estado_datos"] = "SIN DATOS RECIENTES"

        # Última medición del medidor principal configurado por YAML
        ts_medidor = None

        if gateway_activo is not None and device_principal:
            cur.execute("""
                SELECT MAX(CAST(md.timestamp_utc AS INTEGER)) AS ts
                FROM mediciones_detalle md
                LEFT JOIN dispositivos d
                    ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
                WHERE COALESCE(md.gateway_id, d.gateway_id) = ?
                  AND md.source_type = ?
                  AND TRIM(md.device_id) = ?
            """, (
                gateway_activo,
                source_type_principal,
                device_principal
            ))

            row = cur.fetchone()
            ts_medidor = row["ts"] if row else None

        if ts_medidor:
            ts_medidor = int(ts_medidor)

            estado["ultimo_dato_medidor_principal"] = ts_medidor
            estado["edad_medidor_principal_segundos"] = ahora - ts_medidor

            if estado["edad_medidor_principal_segundos"] <= 900:
                estado["estado_medidor_principal"] = "OK"
            else:
                estado["estado_medidor_principal"] = "SIN DATOS RECIENTES"

        # Alias de compatibilidad para frontend viejo
        estado["ultimo_dato_medidor_31"] = estado["ultimo_dato_medidor_principal"]
        estado["edad_medidor_31_segundos"] = estado["edad_medidor_principal_segundos"]
        estado["estado_medidor_31"] = estado["estado_medidor_principal"]

        def ultimo_valor(unit_id, source_type=None, device_id=None, gateway_id=None):
            sql = """
                SELECT md.valor, md.timestamp_utc
                FROM mediciones_detalle md
                LEFT JOIN dispositivos d
                    ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
                WHERE md.unit_id = ?
            """
            params = [unit_id]

            if gateway_id is not None:
                sql += " AND COALESCE(md.gateway_id, d.gateway_id) = ?"
                params.append(int(gateway_id))

            if source_type:
                sql += " AND md.source_type = ?"
                params.append(source_type)

            if device_id:
                sql += " AND TRIM(md.device_id) = ?"
                params.append(str(device_id))

            sql += " ORDER BY CAST(md.timestamp_utc AS INTEGER) DESC LIMIT 1"

            cur.execute(sql, params)
            r = cur.fetchone()

            if not r:
                return None

            return r["valor"]

        # Variables internas del sistema. Se toman del gateway activo.
        estado["ram"] = ultimo_valor(135, gateway_id=gateway_activo)
        estado["cpu"] = ultimo_valor(136, gateway_id=gateway_activo)
        estado["ip_usb0"] = ultimo_valor(137, gateway_id=gateway_activo)
        estado["ip_ethernet"] = ultimo_valor(144, gateway_id=gateway_activo)

        # Variable gateway Connected_Meter
        estado["connected_meter"] = ultimo_valor(
            53,
            source_type="gateway",
            gateway_id=gateway_activo
        )

        conn.close()
        return jsonify(estado)

    except Exception as e:
        conn.close()
        return jsonify({
            "db": "ERROR",
            "error": str(e),
            "config_dashboard": cfg_dashboard
        }), 500


@app.route("/api/config_dashboard")
def api_config_dashboard():
    """
    Configuración activa del dashboard leída desde YAML.

    El .env solo indica cuál configuración YAML se usa como medidor principal:
        DASHBOARD_MEDIDOR_CONFIG=CFG_EASTRON
    """

    return jsonify(obtener_config_dashboard_desde_yml())

def obtener_primer_ultimo_valor(cur, unit_id, inicio, fin, gateway_id, device_id, source_type="device"):
    """
    Obtiene primer y último valor de una variable acumulativa dentro del periodo.

    Se usa para energía acumulada:
        energia_periodo = ultimo - primero

    Usa COALESCE(md.gateway_id, d.gateway_id) porque en mediciones_detalle
    algunos registros de device tienen gateway_id vacío.
    """

    params = [
        int(unit_id),
        int(gateway_id),
        str(source_type),
        str(device_id),
        int(inicio),
        int(fin)
    ]

    cur.execute("""
        SELECT
            CAST(md.valor AS REAL) AS valor,
            CAST(md.timestamp_utc AS INTEGER) AS ts
        FROM mediciones_detalle md
        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
        WHERE md.unit_id = ?
          AND COALESCE(md.gateway_id, d.gateway_id) = ?
          AND md.source_type = ?
          AND TRIM(md.device_id) = ?
          AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
        ORDER BY CAST(md.timestamp_utc AS INTEGER) ASC
        LIMIT 1
    """, params)

    primero = cur.fetchone()

    cur.execute("""
        SELECT
            CAST(md.valor AS REAL) AS valor,
            CAST(md.timestamp_utc AS INTEGER) AS ts
        FROM mediciones_detalle md
        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
        WHERE md.unit_id = ?
          AND COALESCE(md.gateway_id, d.gateway_id) = ?
          AND md.source_type = ?
          AND TRIM(md.device_id) = ?
          AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
        ORDER BY CAST(md.timestamp_utc AS INTEGER) DESC
        LIMIT 1
    """, params)

    ultimo = cur.fetchone()

    return primero, ultimo


def calcular_delta_acumulado(cur, unit_id, inicio, fin, gateway_id, device_id, source_type="device"):
    """
    Calcula energía de periodo a partir de un contador acumulado.

    No usa simplemente último - primero, porque si el rango incluye una
    lectura inicial errónea o una mala decodificación antigua, el KPI se infla.

    Estrategia:
    - Lee todas las muestras del periodo.
    - Suma incrementos positivos entre muestras consecutivas.
    - Ignora deltas negativos.
    - Ignora saltos absurdos configurables.
    """

    max_delta_kwh = float(os.getenv("MAX_DELTA_KWH_MUESTRA", "50"))

    cur.execute("""
        SELECT
            CAST(md.valor AS REAL) AS valor,
            CAST(md.timestamp_utc AS INTEGER) AS ts
        FROM mediciones_detalle md
        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
        WHERE md.unit_id = ?
          AND COALESCE(md.gateway_id, d.gateway_id) = ?
          AND md.source_type = ?
          AND TRIM(md.device_id) = ?
          AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
        ORDER BY CAST(md.timestamp_utc AS INTEGER) ASC
    """, (
        int(unit_id),
        int(gateway_id),
        str(source_type),
        str(device_id),
        int(inicio),
        int(fin)
    ))

    filas = cur.fetchall()

    if len(filas) < 2:
        return None

    total = 0.0
    valor_anterior = None

    for fila in filas:
        valor_actual = float(fila["valor"])

        if valor_anterior is None:
            valor_anterior = valor_actual
            continue

        delta = valor_actual - valor_anterior

        # Contador normal: suma incremento positivo razonable
        if 0 <= delta <= max_delta_kwh:
            total += delta

        # Si delta es negativo, puede ser reset o dato malo: se ignora.
        # Si delta es muy grande, puede ser salto por mala decodificación: se ignora.

        valor_anterior = valor_actual

    return round(total, 3)

def obtener_ultimo_valor_periodo(cur, unit_id, inicio, fin, gateway_id, device_id, source_type="device"):
    """
    Obtiene el último valor de una variable dentro del periodo.
    """

    cur.execute("""
        SELECT
            CAST(md.valor AS REAL) AS valor,
            CAST(md.timestamp_utc AS INTEGER) AS ts
        FROM mediciones_detalle md
        LEFT JOIN dispositivos d
            ON CAST(NULLIF(TRIM(md.device_id), '') AS INTEGER) = d.device_id
        WHERE md.unit_id = ?
          AND COALESCE(md.gateway_id, d.gateway_id) = ?
          AND md.source_type = ?
          AND TRIM(md.device_id) = ?
          AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
        ORDER BY CAST(md.timestamp_utc AS INTEGER) DESC
        LIMIT 1
    """, (
        int(unit_id),
        int(gateway_id),
        str(source_type),
        str(device_id),
        int(inicio),
        int(fin)
    ))

    row = cur.fetchone()

    if not row:
        return None

    return float(row["valor"])
    
from db.solar_config import SolarConfigurationError

@app.errorhandler(SolarConfigurationError)
def _solar_configuration_error(exc):
    return jsonify({"error": str(exc)}), 503


def _solar_branches():
    if DEMO_MODE:
        # IDs belong solely to the marked demonstration fixture.
        return {29: {"gateway": 10, "power": 61, "energy": 104}, 30: {"gateway": 10, "power": 61, "energy": 104}}
    from db.solar_config import solar_branches
    return solar_branches()


@app.route("/api/solar/consolidado")
def api_solar_consolidado():
    """08C: intervalo UTC explícito, no interpreta exportación como generación."""
    from db.solar_consolidado import resumen, optimizar_visual
    from db.solar_economico import tarifa, valoracion, valoracion_generacion
    inicio = request.args.get("inicio", type=int)
    fin = request.args.get("fin", type=int)
    now = int(time.time())
    if inicio is None or fin is None or inicio < 0 or fin <= inicio or fin > 253402300799 or fin - inicio > 366 * 86400:
        return jsonify({"error": "Rango UTC inválido (máximo 366 días)"}), 400
    visual = request.args.get('visual', '0')
    limite = request.args.get('limite_visual', default=1800, type=int)
    if visual not in ('0','1') or limite is None or not 20 <= limite <= 20000:
        return jsonify({'error': 'Parámetros visuales inválidos'}), 400
    try:
        rate, source = tarifa(request.args.get('tarifa_cop_kwh'))
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    conn = get_conn()
    try:
        data = resumen(conn, inicio, fin, now, branches=_solar_branches())
        if visual == '1':
            data = optimizar_visual(data, limite)
        data['economico'] = valoracion(data, rate, source)
        data['economico_generacion'] = valoracion_generacion(data, rate, source)
        return jsonify(data)
    finally:
        conn.close()

@app.route("/api/solar/agrupaciones")
def api_solar_agrupaciones():
    from db.solar_consolidado import agrupaciones
    inicio = request.args.get("inicio", type=int)
    fin = request.args.get("fin", type=int)
    tipo = request.args.get("tipo", "dia")
    now = int(time.time())
    if (inicio is None or fin is None or inicio < 0 or fin <= inicio or fin > 253402300799
            or fin - inicio > 366 * 86400 or tipo not in ("dia", "mes")):
        return jsonify({"error": "Rango o agrupación inválida"}), 400
    conn = get_conn()
    try:
        return jsonify(agrupaciones(conn, inicio, fin, tipo, now, branches=_solar_branches()))
    finally:
        conn.close()


# Gunicorn: un worker configurado; el cerrojo no coordina procesos distintos.
_solar_export_lock = threading.Lock()

def _exportacion_exclusiva(func):
    @functools.wraps(func)
    def wrapped(*args, **kwargs):
        if not _solar_export_lock.acquire(blocking=False):
            return jsonify({'error': 'Ya hay una exportación en curso; inténtelo nuevamente.'}), 429
        try:
            return func(*args, **kwargs)
        except SolarConfigurationError as exc:
            return jsonify({'error': str(exc)}), 503
        except (MemoryError, OSError):
            app.logger.exception('Recursos insuficientes durante exportación solar')
            return jsonify({'error': 'Recursos insuficientes para generar la exportación.'}), 503
        except Exception:
            app.logger.exception('Error de exportación solar')
            return jsonify({'error': 'No se pudo generar la exportación.'}), 500
        finally:
            _solar_export_lock.release()
    return wrapped

# Upper bound on raw rows before building Python time-series objects.  The
# same read transaction is used for the preflight and the actual export.
_SOLAR_EXPORT_MAX_SAMPLES = 30000

def _solar_export_preflight(conn, branches, inicio, fin, now):
    from db.solar_consolidado import _max_gap
    count = 0
    inside = False
    for device, branch in branches.items():
        for unit in set(branch[k] for k in ('power', 'energy', 'positive_energy') if k in branch):
            is_energy = unit in (branch.get('energy'), branch.get('positive_energy'))
            start = max(0, inicio - _max_gap()) if is_energy else inicio
            end = min(now, fin + _max_gap()) if is_energy else fin - 1
            remaining = _SOLAR_EXPORT_MAX_SAMPLES - count
            rows = conn.execute("""SELECT md.timestamp_utc FROM mediciones_detalle md
                JOIN dispositivos d ON d.device_id = CAST(md.device_id AS INTEGER)
                WHERE TRIM(md.device_id) = ? AND d.gateway_id = ?
                  AND (md.gateway_id IS NULL OR md.gateway_id = ?)
                  AND (md.source_type = 'device' OR md.source_type IS NULL)
                  AND md.unit_id = ? AND md.timestamp_utc NOT GLOB '*[^0-9]*'
                  AND md.timestamp_utc <> '' AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
                LIMIT ?""", (str(device), branch['gateway'], branch['gateway'], unit, start, end, remaining + 1))
            for (timestamp,) in rows:
                count += 1
                inside = inside or inicio <= int(timestamp) < fin
            if count > _SOLAR_EXPORT_MAX_SAMPLES:
                return -1, inside
    return count, inside

@app.route("/api/solar/exportar")
@_exportacion_exclusiva
def api_solar_exportar():
    """CSV/Excel solar con intervalo, calidad y cobertura explícitos."""
    import csv
    from io import StringIO
    from db.solar_consolidado import resumen
    from db.reporte_excel import crear_reporte_solar_consolidado
    from db.solar_economico import tarifa, valoracion_generacion, importe
    inicio = request.args.get('inicio', type=int)
    fin = request.args.get('fin', type=int)
    formato = request.args.get('formato', 'csv')
    now = int(time.time())
    if (inicio is None or fin is None or inicio < 0 or fin <= inicio or fin > 253402300799
            or fin - inicio > 366 * 86400 or formato not in ('csv', 'xlsx')):
        return jsonify({'error': 'Rango o formato inválido'}), 400
    # Ajustables solo hacia abajo hasta verificar capacidad en el dispositivo.
    maximo = 1  # 08E.1: no habilitar rangos extensos antes de validar recursos.
    nombre_limite = 'SAMEE_SOLAR_CSV_MAX_DAYS' if formato == 'csv' else 'SAMEE_SOLAR_XLSX_MAX_DAYS'
    try:
        maximo = min(maximo, max(1, int(os.getenv(nombre_limite, str(maximo)))))
    except ValueError:
        return jsonify({'error': 'Configuración de límite de exportación inválida.'}), 503
    if fin - inicio > maximo * 86400:
        return jsonify({'error': f'El límite inicial para {formato.upper()} es {maximo} día(s).'}), 400
    economic = request.args.get('economico', '0')
    if economic not in ('0', '1'):
        return jsonify({'error': 'Modalidad económica inválida'}), 400
    try:
        rate, source = tarifa(request.args.get('tarifa_cop_kwh')) if economic == '1' else (None, None)
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    conn = get_conn()
    try:
        branches = _solar_branches()
        if not conn.in_transaction:
            conn.execute('BEGIN')
        count, inside = _solar_export_preflight(conn, branches, inicio, fin, now)
        if count < 0:
            return jsonify({'error': 'Demasiadas lecturas para exportar; reduzca el intervalo.'}), 413
        if count == 0:
            return jsonify({'error': 'No hay lecturas para el periodo solicitado.'}), 404
        data = resumen(conn, inicio, fin, now, limitar_energia=False, branches=branches)
        if not inside and not any(item.get('generacion_periodo', {}).get('kwh') is not None or item['exportacion_periodo'].get('kwh') is not None for item in data['dispositivos'].values()):
            return jsonify({'error': 'No hay lecturas para el periodo solicitado.'}), 404
    finally:
        conn.close()
    solar_generation = any('contador_positivo_kwh' in item for item in data['dispositivos'].values())
    valuation = valoracion_generacion(data, rate, source) if economic == '1' and solar_generation else None
    columnas = ['inicio_utc', 'fin_utc', 'zona_horaria', 'timestamp_utc', 'device_id',
                'variable', 'valor', 'unidad', 'calidad', 'metodo', 'cobertura_completa',
                'serie_energia_reducida', 'control_salto']
    if economic == '1':
        columnas += ['tarifa_cop_kwh', 'moneda', 'valor_cop', 'naturaleza', 'fuente_tarifa']
        if solar_generation:
            columnas += ['valoracion_provisional', 'estado_valoracion']
    if any('contador_positivo_kwh' in item for item in data['dispositivos'].values()):
        columnas += ['gateway_id', 'cobertura_inicio_utc', 'cobertura_fin_utc']
    def filas():
        yield columnas
        def fila(timestamp, device, variable, valor, unidad, calidad, metodo=None, cobertura=None, coverage=None):
            item = data['dispositivos'].get(device)
            control = item['exportacion_periodo']['control_salto'] if item else 'ver_por_dispositivo'
            result = [inicio, fin, 'America/Bogota', timestamp, device, variable, valor, unidad,
                      calidad, metodo, cobertura, data['exportacion_serie_limitada'], control]
            if economic == '1' and not solar_generation:
                value = importe(valor, rate) if unidad == 'kWh' else None
                nature = 'estimacion_exportacion_fuera_de_rango' if unidad == 'kWh' and valor is not None and value is None else 'estimacion_exportacion'
                result += [str(rate), 'COP', value, nature, source]
            elif economic == '1':
                # Solo importes del contrato económico, sobre cobertura común.
                entry = None
                if variable == 'generacion_comun_periodo' and device != 'total':
                    entry = valuation['dispositivos'].get(device)
                elif variable == 'generacion_periodo' and device == 'total':
                    entry = valuation['total']
                result += [str(rate), 'COP', entry['valor_cop'] if entry else None,
                           'referencia_generacion' if entry else None, source,
                           entry.get('provisional') if entry else None,
                           entry['estado'] if entry else None]
            if any('contador_positivo_kwh' in item for item in data['dispositivos'].values()):
                result += [data['gateway_id'], coverage.get('inicio_utc') if coverage else None, coverage.get('fin_utc') if coverage else None]
            return result
        for device in data['dispositivos']:
            item = data['dispositivos'][device]
            energy = item['exportacion_periodo']
            yield fila(None, device, 'exportacion_periodo', energy['kwh'], 'kWh',
                       energy['quality'], energy['metodo'], energy['cobertura']['completa'])
            if 'contador_positivo_kwh' in item:
                generation = item['generacion_periodo']
                yield fila(None, device, 'generacion_periodo', generation['kwh'], 'kWh', generation['quality'], generation['metodo'], generation['cobertura']['completa'], generation['cobertura'])
                common = data.get('generacion_comun_por_rama', {}).get(device)
                if common:
                    yield fila(None, device, 'generacion_comun_periodo', common.get('kwh'), 'kWh', common.get('quality'), common.get('metodo'), None, data['generacion_total_kwh'].get('cobertura'))
                yield fila(item['contador_positivo_timestamp_utc'], device, 'contador_positivo', item['contador_positivo_kwh'], 'kWh', generation['quality'])
                yield fila(item['contador_timestamp_utc'], device, 'contador_inverso', item['contador_inverso_kwh'], 'kWh', energy['quality'])
            for point in item['potencia_serie_kw']:
                yield fila(point['timestamp_utc'], device, 'potencia', point['valor'], 'kW', 'observada_provisional')
        yield fila(None, 'total', 'exportacion_periodo', data['exportacion_total_kwh']['valor'], 'kWh',
                   data['exportacion_total_kwh']['quality'], data['participacion_quality'])
        if any('contador_positivo_kwh' in item for item in data['dispositivos'].values()):
            coverage = data['generacion_total_kwh'].get('cobertura')
            yield fila(None, 'total', 'generacion_periodo', data['generacion_total_kwh']['valor'], 'kWh', data['generacion_total_kwh']['quality'], None, coverage['completa'] if coverage else None, coverage)
        for point in data['potencia_total_serie_kw']:
            yield fila(point['timestamp_utc'], 'total', 'potencia', point['valor'], 'kW', point['quality'])
        for point in data['exportacion_serie_kwh']:
            for device in data['dispositivos']:
                yield fila(point['timestamp_utc'], device, 'exportacion_acumulada_periodo',
                           point['dispositivos_kwh'][device], 'kWh', point['quality'])
            yield fila(point['timestamp_utc'], 'total', 'exportacion_acumulada_periodo',
                       point['total_kwh'], 'kWh', point['quality'])
        if any('contador_positivo_kwh' in item for item in data['dispositivos'].values()):
            for device, share in data['participacion_generacion_porcentaje'].items():
                yield fila(None, device, 'participacion_generacion', share, '%', data['participacion_generacion_quality'])
            for point in data['generacion_serie_kwh']:
                for device in data['dispositivos']:
                    yield fila(point['timestamp_utc'], device, 'generacion_acumulada_periodo', point['dispositivos_kwh'][device], 'kWh', point['quality'])
                yield fila(point['timestamp_utc'], 'total', 'generacion_acumulada_periodo', point['total_kwh'], 'kWh', point['quality'])
    if formato == 'xlsx':
        output = crear_reporte_solar_consolidado(filas())
        return send_file(output, as_attachment=True, download_name=f'solar_{inicio}_{fin}.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    # Materializar con límite antes de enviar para no entregar archivos parciales.
    from io import BytesIO
    output = BytesIO()
    output.write(b'\xef\xbb\xbf')
    text = StringIO(newline='')
    writer = csv.writer(text)
    for row in filas():
        text.seek(0)
        text.truncate(0)
        writer.writerow(row)
        encoded = text.getvalue().encode('utf-8')
        if output.tell() + len(encoded) > 32 * 1024 * 1024:
            return jsonify({'error': 'Exportación demasiado grande; reduzca el intervalo.'}), 413
        output.write(encoded)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=f'solar_{inicio}_{fin}.csv', mimetype='text/csv')



if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=8080,
        debug=True
    )
