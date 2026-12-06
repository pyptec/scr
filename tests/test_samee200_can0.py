import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("samee_can0", Path(__file__).resolve().parents[1] / "deploy/samee200-can0.py")
can = importlib.util.module_from_spec(spec)
spec.loader.exec_module(can)

GOOD = "2: can0: <NOARP,UP,LOWER_UP> mtu 16\n    can state ERROR-ACTIVE (LISTEN-ONLY) restart-ms 0\n      bitrate 250000 sample-point 0.875\n"
DOWN = GOOD.replace("NOARP,UP,LOWER_UP", "NOARP")


class CanSetupTests(unittest.TestCase):
    def test_idempotent_and_restart(self):
        with patch.object(can, "run", return_value=GOOD) as run:
            can.main()
            can.main()
        self.assertEqual(run.call_count, 2)
        self.assertTrue(all(call.args[0] == "-details" for call in run.call_args_list))

    def test_down_and_incorrect_configuration(self):
        for state in (DOWN, GOOD.replace("250000", "500000"), GOOD.replace("LISTEN-ONLY", "LOOPBACK"), GOOD.replace("restart-ms 0", "restart-ms 100")):
            with self.subTest(state=state), patch.object(can, "run", side_effect=[state] + ([""] if state != DOWN else []) + ["", "", GOOD]) as run:
                can.main()
                calls = [x.args for x in run.call_args_list]
                self.assertIn(("link", "set", "dev", "can0", "type", "can", "bitrate", "250000", "listen-only", "on", "restart-ms", "0"), calls)
                self.assertFalse(any("send" in arg for call in calls for arg in call))

    def test_missing_can(self):
        with patch.object(can, "run", side_effect=subprocess.CalledProcessError(1, "ip")), patch.object(can.time, "sleep"):
            with self.assertRaises(RuntimeError):
                can.main()

    def test_verification_failure(self):
        with patch.object(can, "run", side_effect=[DOWN, "", "", DOWN]):
            with self.assertRaises(RuntimeError):
                can.main()

    def test_check_only_does_not_modify(self):
        with patch.object(can, "run", return_value=DOWN) as run:
            with self.assertRaises(RuntimeError):
                can.main(check_only=True)
            self.assertEqual(run.call_count, 1)
