import json
import logging
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import yaml

with patch('logging.FileHandler', return_value=logging.NullHandler()), patch.dict('sys.modules', {'Temp': None}):
    import util


def address(value, family=socket.AF_INET):
    return SimpleNamespace(address=value, family=family)


class CellularTelemetryTests(unittest.TestCase):
    def test_interface_priority_and_validity(self):
        cases = [
            ({'wwan0': [address('169.254.1.1'), address('100.64.1.2')], 'usb0': [address('10.1.1.2')]}, '100.64.1.2'),
            ({'usb0': [address('10.1.1.2')]}, '10.1.1.2'),
            ({'eth0': [address('192.168.1.2')]}, None),
            ({'wwan0': [address('bad'), address('::1', socket.AF_INET6)]}, None),
        ]
        for interfaces, expected in cases:
            with self.subTest(interfaces=interfaces), patch.object(util.psutil, 'net_if_addrs', return_value=interfaces):
                self.assertEqual(util.obtener_ip_celular(), expected)

    def test_interface_error_does_not_raise(self):
        with patch.object(util.psutil, 'net_if_addrs', side_effect=OSError('unavailable')):
            self.assertIsNone(util.obtener_ip_celular())

    def test_payload_contract_and_independent_ethernet(self):
        with open('device/sistema.yml', encoding='utf-8') as source:
            cfg = yaml.safe_load(source)['medidores']['variables_del_sistema']
        with patch.object(util, 'Temp', None), patch.object(util.psutil, 'virtual_memory', return_value=SimpleNamespace(percent=31)), \
             patch.object(util.psutil, 'cpu_percent', return_value=7), patch.object(util, 'primera_eth_disponible', return_value='eth0'), \
             patch.object(util, 'iface_exists', return_value=True), patch.object(util, 'iface_operstate', return_value='up'), \
             patch.object(util, 'iface_ip4', return_value='192.168.3.4'), patch.object(util, 'cargar_configuracion', return_value=cfg), \
             patch.object(util, 'obtener_ip_celular', return_value='100.64.1.2'), patch.object(util, 'get__time_utc', return_value='123'):
            payload = json.loads(json.dumps(util.payload_estado_sistema_y_medidor()))
        item = payload['d'][0]
        self.assertEqual(item['g'], 58)
        self.assertEqual(item['u'], [1, 135, 136, 137, 144])
        self.assertEqual(item['v'][3:], ['1006412', '19216834'])
        self.assertEqual(len(item['u']), len(item['v']))

    def test_usb0_function_remains_specific(self):
        with patch.object(util.psutil, 'net_if_addrs', return_value={'wwan0': [address('100.64.1.2')]}):
            self.assertIsNone(util.obtener_ip_usb0())

    def test_missing_cellular_does_not_substitute_ethernet(self):
        cfg = {'id_device': 58, 'unidades': [{'codigo': x} for x in (1, 135, 136, 137, 144)]}
        with patch.object(util, 'Temp', None), patch.object(util.psutil, 'virtual_memory', return_value=SimpleNamespace(percent=0)), \
             patch.object(util.psutil, 'cpu_percent', return_value=0), patch.object(util, 'primera_eth_disponible', return_value='eth0'), \
             patch.object(util, 'iface_exists', return_value=True), patch.object(util, 'iface_operstate', return_value='up'), \
             patch.object(util, 'iface_ip4', return_value='192.168.3.4'), patch.object(util, 'cargar_configuracion', return_value=cfg), \
             patch.object(util, 'obtener_ip_celular', return_value=None):
            item = util.payload_estado_sistema_y_medidor()['d'][0]
        self.assertEqual(item['v'][3:], ['0', '19216834'])
