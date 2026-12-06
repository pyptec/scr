import json
import tempfile
import unittest
from pathlib import Path
from api.ethernet_status import read_status


class EthernetStatusTest(unittest.TestCase):
    def test_read_only_eth0(self):
        commands = []
        def run(args):
            commands.append(args)
            if args[0] == 'ip':
                return json.dumps([{'ifname': 'eth0', 'addr_info': [{'family': 'inet', 'local': '192.168.20.5', 'prefixlen': 24}]}])
            if args[2] == 'GENERAL.CONNECTION':
                return 'LAN profile\n'
            if args[2] == 'GENERAL.CON-UUID':
                return '12345678-1234-1234-1234-123456789abc\n'
            return {'IP4.GATEWAY':'192.168.20.1', 'ipv4.method':'manual', 'ipv4.addresses':'192.168.20.5/24', 'ipv4.gateway':'--', 'ipv4.dns':'1.1.1.1', 'ipv4.routes':'', 'ipv4.never-default':'yes'}[args[2]]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'address').write_text('00:11:22:33:44:55')
            (root / 'operstate').write_text('up')
            result = read_status(run, root)
        self.assertEqual(result['addresses'][0]['mask'], '255.255.255.0')
        self.assertEqual(result['profile'], 'LAN profile')
        self.assertEqual(result['active_gateway'], '192.168.20.1')
        self.assertEqual(result['persistent']['method'], 'manual')
        self.assertEqual(result['persistent']['never-default'], 'yes')
        self.assertTrue(all(c[0] in ('ip', 'nmcli') and ('eth0' in c or result['profile_uuid'] in c) for c in commands))

    def test_reject_wrong_interface(self):
        with self.assertRaises(ValueError):
            read_status(lambda _: '[{"ifname":"wlan0"}]')

    def test_disconnected_profile_and_ambiguity(self):
        first = '12345678-1234-1234-1234-123456789abc'
        second = '22345678-1234-1234-1234-123456789abc'
        def reader(ids):
            def run(args):
                if args[0] == 'ip':
                    return '[{"ifname":"eth0","addr_info":[]}]'
                field = args[2]
                if field == 'UUID':
                    return '\n'.join(ids)
                return {'GENERAL.CONNECTION':'--', 'GENERAL.CON-UUID':'--', 'IP4.GATEWAY':'--',
                        'connection.type':'802-3-ethernet', 'connection.interface-name':'eth0',
                        'connection.id':'LAN', 'ipv4.method':'manual', 'ipv4.addresses':'10.0.0.5/24',
                        'ipv4.gateway':'--', 'ipv4.dns':'1.1.1.1', 'ipv4.routes':'--',
                        'ipv4.never-default':'yes'}[field]
            return run
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'address').write_text('00:11:22:33:44:55')
            (root / 'operstate').write_text('down')
            result = read_status(reader([first]), root)
            self.assertEqual(result['addresses'], [])
            self.assertEqual(result['persistent']['addresses'], '10.0.0.5/24')
            self.assertEqual(result['persistent']['dns'], '1.1.1.1')
            with self.assertRaises(ValueError):
                read_status(reader([first, second]), root)
