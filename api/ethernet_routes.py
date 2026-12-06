"""HTTP Ethernet: solo validación sin efectos; estado cerrado hasta autorización."""
import hmac
import secrets
import time
import sqlite3
from contextlib import closing
from pathlib import Path
from flask import Blueprint, current_app, jsonify, request, session, render_template
from api.ethernet_status import read_status
from werkzeug.security import check_password_hash
from api.ethernet_validation import validate_static_ipv4

ethernet = Blueprint('ethernet', __name__)

def reserve_attempt():
    """Atomically rate-limit all workers using a pre-provisioned SQLite file."""
    path = current_app.config.get('NETWORK_ADMIN_RATE_DB')
    if not path:
        raise RuntimeError('Falta base del limitador')
    uri = Path(path).resolve().as_uri() + '?mode=rw'
    with closing(sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS attempts (created REAL NOT NULL)')
        now = time.time()
        db.execute('DELETE FROM attempts WHERE created <= ?', (now - 60,))
        count = db.execute('SELECT count(*) FROM attempts').fetchone()[0]
        if count >= 5:
            db.execute('COMMIT')
            return False
        db.execute('INSERT INTO attempts (created) VALUES (?)', (now,))
        db.execute('COMMIT')
        return True


def admin_ready():
    return bool(current_app.secret_key and current_app.config.get('NETWORK_ADMIN_USER') and
                current_app.config.get('NETWORK_ADMIN_PASSWORD_HASH'))


def authorized():
    return admin_ready() and session.get('network_admin') is True


@ethernet.get('/dashboard/red')
def network_page():
    admin = authorized()
    response = current_app.make_response(render_template('ethernet.html', admin=admin, csrf=session.get('network_csrf', '') if admin else ''))
    response.headers['Cache-Control'] = 'no-store'
    return response


@ethernet.get('/admin/red/login')
def login_page():
    if not admin_ready():
        return 'Administración no disponible', 503, {'Cache-Control': 'no-store'}
    response = current_app.make_response(render_template('ethernet_login.html'))
    response.headers['Cache-Control'] = 'no-store'
    return response


@ethernet.post('/api/red/login')
def login():
    if not admin_ready():
        return jsonify(error='Administración no disponible'), 503
    if not request.is_json or request.content_length is None or request.content_length > 2048:
        return jsonify(error='Solicitud inválida'), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'username', 'password'} or any(not isinstance(v, str) or len(v) > 256 for v in data.values()):
        return jsonify(error='Solicitud inválida'), 400
    try:
        if not reserve_attempt():
            return jsonify(error='Demasiados intentos'), 429
    except (sqlite3.Error, OSError, RuntimeError, ValueError):
        current_app.logger.exception('Limitador administrativo no disponible')
        return jsonify(error='Administración no disponible'), 503
    username_ok = hmac.compare_digest(data['username'].encode('utf-8'), current_app.config['NETWORK_ADMIN_USER'].encode('utf-8'))
    try:
        password_ok = check_password_hash(current_app.config['NETWORK_ADMIN_PASSWORD_HASH'], data['password'])
    except (ValueError, TypeError):
        password_ok = False
    if not (username_ok and password_ok):
        current_app.logger.warning('Fallo de autenticacion administrativa de red')
        return jsonify(error='Credenciales inválidas'), 401
    session.clear()
    session['network_admin'] = True
    session['network_csrf'] = secrets.token_urlsafe(32)
    session.permanent = True
    current_app.logger.info('Inicio de sesion administrativa de red')
    return jsonify(csrf=session['network_csrf'])


@ethernet.post('/api/red/logout')
def logout():
    if not authorized():
        return jsonify(error='No autorizado'), 401
    token = request.headers.get('X-CSRF-Token', '')
    if not hmac.compare_digest(token, session.get('network_csrf', '')):
        return jsonify(error='CSRF inválido'), 403
    session.clear()
    return jsonify(ok=True)


@ethernet.get('/api/red/estado')
def ethernet_status():
    try:
        status = read_status()
        saved = status.get('persistent')
        response = jsonify(interface='eth0', addresses=status.get('addresses', []),
                           link=status.get('link'), profile=status.get('profile'),
                           active_gateway=status.get('active_gateway'),
                           persistent={key: saved.get(key) for key in ('method', 'addresses', 'gateway', 'dns')} if saved else None)
    except Exception:
        current_app.logger.exception('No se pudo consultar Ethernet')
        response = jsonify(error='No se pudo consultar Ethernet; revise el perfil de eth0')
        response.status_code = 503
    response.headers['Cache-Control'] = 'no-store'
    return response


@ethernet.post('/api/red/validar')
def ethernet_validate():
    if not authorized():
        return jsonify(error='No autorizado'), 401
    if request.content_length is None or request.content_length > 1024 or not request.is_json:
        return jsonify(error='Solicitud inválida'), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'address', 'mask', 'gateway'}:
        return jsonify(error='Solicitud inválida'), 400
    try:
        return jsonify(validate_static_ipv4(data['address'], data['mask'], data['gateway']))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
