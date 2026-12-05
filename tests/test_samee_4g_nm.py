"""Static checks only; no NetworkManager or modem access."""
import configparser
import unittest
from pathlib import Path


class ProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = configparser.ConfigParser()
        cls.profile.read(Path(__file__).resolve().parents[1] / 'deploy/networkmanager/samee-4g.nmconnection')

    def test_profile_does_not_autostart(self):
        self.assertEqual(self.profile['connection']['type'], 'gsm')
        self.assertFalse(self.profile.getboolean('connection', 'autoconnect'))
        self.assertEqual(self.profile.getint('connection', 'autoconnect-retries'), 0)

    def test_apn(self):
        self.assertEqual(self.profile['gsm']['apn'], 'internet.comcel.com.co')

    def test_no_default_or_automatic_dns(self):
        self.assertTrue(self.profile.getboolean('ipv4', 'never-default'))
        self.assertTrue(self.profile.getboolean('ipv4', 'ignore-auto-dns'))
        self.assertEqual(self.profile['ipv6']['method'], 'disabled')

    def test_no_fixed_device_or_credentials(self):
        self.assertNotIn('interface-name', self.profile['connection'])
        self.assertNotIn('password', self.profile['gsm'])


if __name__ == '__main__':
    unittest.main()
