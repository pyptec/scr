import ast
import logging
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

with patch('logging.FileHandler', return_value=logging.NullHandler()), patch.dict('sys.modules', {'Temp': None}):
    import util


class ConnectivityTests(unittest.TestCase):
    def test_probe_only_runs_bounded_ping(self):
        with patch.object(util.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as run:
            self.assertTrue(util.observar_conectividad())
        self.assertEqual(run.call_args.args[0], ['ping', '-c', '1', '-W', '2', '1.1.1.1'])
        self.assertEqual(run.call_args.kwargs['timeout'], 4)

    def test_probe_failure_and_timeout(self):
        with patch.object(util.subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
            self.assertFalse(util.observar_conectividad())

    def test_route_observation_uses_udp_without_sending(self):
        sock = Mock()
        sock.__enter__ = Mock(return_value=sock)
        sock.__exit__ = Mock(return_value=False)
        sock.getsockname.return_value = ('100.64.1.2', 12345)
        with patch.object(util.socket, 'socket', return_value=sock), patch.object(util.psutil, 'net_if_addrs', return_value={'wwan0':[SimpleNamespace(family=util.socket.AF_INET, address='100.64.1.2')]}):
            self.assertEqual(util.observar_interfaz_salida(), 'wwan0')
        sock.send.assert_not_called()
        sock.sendto.assert_not_called()
        with patch.object(util.subprocess, 'run', side_effect=subprocess.TimeoutExpired('ping', 4)):
            self.assertFalse(util.observar_conectividad())

    def test_main_never_calls_old_network_managers(self):
        tree = ast.parse(Path('pypmedidores.py').read_text(encoding='utf-8'))
        calls = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and isinstance(n.func.value, ast.Name) and n.func.value.id == 'util'}
        self.assertFalse(calls & {'ensure_internet_failover', 'check_internet_connection', 'check_usb_connection',
                                  'heal_usb0', 'repair_dns', 'usb0_reenumerate', 'enable_interface', 'run_in_thread'})
        self.assertIn('observar_conectividad', calls)

    def test_publication_attempts_aws_independently_of_icmp(self):
        from tests.test_acquisition_08b4 import extract
        aws = SimpleNamespace(local_only=lambda: False, connect_to_mqtt=Mock(return_value=None),
                              publish_mediciones=Mock(return_value='queued'), disconnect_from_aws_iot=Mock())
        u = SimpleNamespace(logging=logging.getLogger('test'), observar_conectividad=Mock(side_effect=AssertionError('must not gate AWS')))
        save = Mock(return_value=7)
        fn = extract('pypmedidores.py', 'publicar_o_encolar_payload', {'util': u, 'awsaccess': aws, 'guardar_medicion': save, 'marcar_medicion_enviada': Mock()})
        self.assertEqual(fn('{"d":[]}'), 'queued')
        save.assert_called_once()
        aws.connect_to_mqtt.assert_called_once()
        aws.publish_mediciones.assert_called_once_with(None, '{"d":[]}', medicion_id=7)
