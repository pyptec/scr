import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from flask import Flask
from api.ethernet_routes import ethernet
from api import ethernet_routes
from werkzeug.security import generate_password_hash


class EthernetHttpTest(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__, template_folder=str(Path(__file__).resolve().parents[1] / 'templates'))
        app.secret_key = 'test-only-not-for-deployment'
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        db = Path(self.temp.name) / 'attempts.sqlite'
        db.touch()
        app.config.update(NETWORK_ADMIN_USER='test-admin', NETWORK_ADMIN_PASSWORD_HASH=generate_password_hash('test-password'), NETWORK_ADMIN_RATE_DB=str(db), SESSION_COOKIE_SECURE=False, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict')
        app.register_blueprint(ethernet)
        app.testing = True
        self.client = app.test_client()

    def login(self):
        return self.client.post('/api/red/login', json={'username':'test-admin','password':'test-password'}, base_url='https://localhost')

    def test_status_public_filters_unnecessary_data(self):
        with patch('api.ethernet_routes.read_status', return_value={'interface':'eth0', 'addresses':[], 'mac':'secret', 'profile_uuid':'secret', 'persistent':{'addresses':'10.0.0.5/24', 'dns':'1.1.1.1', 'routes':'secret'}}):
            response = self.client.get('/api/red/estado')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertNotIn('mac', response.get_json())
        self.assertNotIn('profile_uuid', response.get_json())
        self.assertNotIn('routes', response.get_json()['persistent'])

    def test_validation_and_injection(self):
        self.assertEqual(self.login().status_code, 200)
        valid = {'address': '192.168.10.8', 'mask': '255.255.255.0', 'gateway': ''}
        response = self.client.post('/api/red/validar', json=valid, base_url='https://localhost')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['prefix'], 24)
        valid['address'] = '192.168.10.8;id'
        self.assertEqual(self.client.post('/api/red/validar', json=valid, base_url='https://localhost').status_code, 400)

    def test_mutating_endpoints_do_not_exist(self):
        for path in ('configurar', 'confirmar', 'cancelar'):
            for method in ('get', 'post', 'put', 'patch', 'delete'):
                with self.subTest(path=path, method=method):
                    self.assertEqual(getattr(self.client, method)('/api/red/' + path).status_code, 404)

    def test_page_public_and_admin_session(self):
        self.assertEqual(self.client.get('/dashboard/red', base_url='https://localhost').status_code, 200)
        self.login()
        response = self.client.get('/dashboard/red', base_url='https://localhost')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Aplicar configuraci', response.data)
        self.assertIn(b'disabled', response.data)
        with patch('api.ethernet_routes.read_status', return_value={'interface': 'eth0', 'addresses': []}):
            response = self.client.get('/api/red/estado', base_url='https://localhost')
            self.assertEqual(response.get_json()['interface'], 'eth0')

    def test_reject_extra_fields(self):
        self.login()
        response = self.client.post('/api/red/validar', json={'address':'192.168.1.2', 'mask':'255.255.255.0', 'gateway':'', 'interface':'wlan0'}, base_url='https://localhost')
        self.assertEqual(response.status_code, 400)

    def test_auth_http_and_csrf(self):
        http = self.client.post('/api/red/login', json={'username':'test-admin','password':'test-password'})
        self.assertEqual(http.status_code, 200)
        self.assertIn('HttpOnly', http.headers['Set-Cookie'])
        self.assertIn('SameSite=Strict', http.headers['Set-Cookie'])
        self.assertEqual(self.client.get('/dashboard/red').status_code, 200)
        token = self.login().get_json()['csrf']
        self.assertEqual(self.client.post('/api/red/logout', base_url='https://localhost').status_code, 403)
        self.assertEqual(self.client.post('/api/red/logout', headers={'X-CSRF-Token': token}, base_url='https://localhost').status_code, 200)
        self.assertEqual(self.client.post('/api/red/validar', json={}, base_url='https://localhost').status_code, 401)

    def test_rate_limit(self):
        for _ in range(5):
            self.assertEqual(self.client.post('/api/red/login', json={'username':'x','password':'bad'}, base_url='https://localhost').status_code, 401)
        self.assertEqual(self.login().status_code, 429)

    def test_limiter_is_shared_across_app_instances(self):
        for _ in range(5):
            self.client.post('/api/red/login', json={'username':'x','password':'bad'})
        other = Flask('other')
        other.secret_key = 'another-test-key'
        other.config.update(self.client.application.config)
        other.register_blueprint(ethernet)
        self.assertEqual(other.test_client().post('/api/red/login', json={'username':'test-admin','password':'test-password'}).status_code, 429)
