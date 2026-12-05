import configparser
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DeploymentTests(unittest.TestCase):
    def test_production_profile_requires_explicit_activation(self):
        p = configparser.ConfigParser()
        p.read(ROOT / 'deploy/networkmanager/samee-4g-produccion.nmconnection')
        self.assertEqual(p['gsm']['apn'], 'internet.comcel.com.co')
        self.assertFalse(p.getboolean('connection', 'autoconnect'))
        self.assertEqual(p.getint('connection', 'autoconnect-retries'), 0)
        self.assertFalse(p.getboolean('ipv4', 'never-default'))
        self.assertFalse(p.getboolean('ipv4', 'ignore-auto-dns'))

    def test_web_service_is_separate_and_read_only(self):
        p = configparser.ConfigParser(interpolation=None, strict=False)
        p.read(ROOT / 'deploy/systemd/samee-dashboard.service')
        self.assertEqual(p['Service']['user'], 'pi')
        self.assertIn('SAMEE_DB_PATH=', p['Service']['environment'])
        self.assertIn('gunicorn', p['Service']['execstart'])
        self.assertIn('api.app:app', p['Service']['execstart'])
        command = p['Service']['execstart']
        self.assertEqual(command.count('--bind'), 1)
        self.assertIn('--bind 0.0.0.0:8080', command)
        self.assertNotIn('SAMEE_DASHBOARD_', command)
        self.assertNotIn('environmentfile', p['Service'])
        self.assertEqual(p['Service']['workingdirectory'], '/home/pi/SAMEE200-PANELES/scr')
        self.assertIn('/home/pi/medidorsamee200paneles/bin/gunicorn', command)
        self.assertEqual(p['Service']['restart'], 'on-failure')
        self.assertNotIn('network-online.target', p['Unit'].get('after', ''))

    def test_experimental_network_routes_are_not_registered(self):
        text = (ROOT / 'api/app.py').read_text(encoding='utf-8')
        self.assertNotIn('register_blueprint(ethernet)', text)
        self.assertNotIn('"grupos", "red"', text)


if __name__ == '__main__':
    unittest.main()
