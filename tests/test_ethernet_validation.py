import unittest
from api.ethernet_validation import validate_static_ipv4


class EthernetValidationTest(unittest.TestCase):
    def test_valid_address(self):
        result = validate_static_ipv4('192.168.20.15', '255.255.255.0', '192.168.20.1')
        self.assertEqual(result['prefix'], 24)
        self.assertEqual(result['dashboard_url'], 'http://192.168.20.15:8080/dashboard')

    def test_reject_invalid_inputs(self):
        for ip, mask, gateway in [
            ('192.168.20.1;id', '255.255.255.0', '192.168.20.2'),
            ('192.168.20.1', '255.0.255.0', '192.168.20.2'),
            ('192.168.20.0', '255.255.255.0', '192.168.20.1'),
            ('192.168.20.255', '255.255.255.0', '192.168.20.1'),
            ('192.168.20.5', '255.255.255.0', '192.168.21.1'),
            ('192.168.20.5', '255.255.255.0', '192.168.20.5'),
            ('192.168.20.5', '24', '192.168.20.1'),
        ]:
            with self.subTest(ip=ip, mask=mask, gateway=gateway):
                with self.assertRaises(ValueError):
                    validate_static_ipv4(ip, mask, gateway)

    def test_gateway_optional(self):
        self.assertIsNone(validate_static_ipv4('192.168.20.5', '255.255.255.0', '')['gateway'])

    def test_dns_and_local_network_conflicts(self):
        result = validate_static_ipv4('192.168.20.5', '255.255.255.0', dns=['1.1.1.1', '8.8.8.8'], local_networks=['192.168.5.0/24'])
        self.assertEqual(result['dns'], ['1.1.1.1', '8.8.8.8'])
        self.assertEqual(validate_static_ipv4('192.168.20.5', '255.255.255.0', dns=[])['dns'], [])
        for value in (['1.1.1.1;id'], ['127.0.0.1'], [''], '1.1.1.1', ['1.1.1.1'] * 4):
            with self.subTest(dns=value), self.assertRaises(ValueError):
                validate_static_ipv4('192.168.20.5', '255.255.255.0', dns=value)
        with self.assertRaises(ValueError):
            validate_static_ipv4('192.168.5.12', '255.255.255.0', local_networks=['192.168.5.0/24'])


if __name__ == '__main__':
    unittest.main()
