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
NORMAL = GOOD.replace("(LISTEN-ONLY) restart-ms 0", "restart-ms 100")


class CanSetupTests(unittest.TestCase):
    def test_both_ip_output_formats_and_no_false_normal(self):
        real_listen = GOOD.replace("can state ERROR-ACTIVE (LISTEN-ONLY)", "can <LISTEN-ONLY> state ERROR-ACTIVE")
        self.assertTrue(can.configured(real_listen))
        self.assertTrue(can.configured(NORMAL, "normal-ack"))
        self.assertTrue(can.configured(NORMAL.replace("ERROR-ACTIVE restart", "ERROR-ACTIVE (berr-counter tx 0 rx 0) restart"), "normal-ack"))
        self.assertFalse(can.configured(GOOD, "normal-ack"))
        self.assertFalse(can.configured(NORMAL))
        self.assertFalse(can.configured(NORMAL.replace("can state", "can <LOOPBACK> state"), "normal-ack"))
        self.assertFalse(can.configured(NORMAL.replace("250000", "500000"), "normal-ack"))
        self.assertFalse(can.configured(NORMAL.replace("restart-ms 100", "restart-ms 0"), "normal-ack"))
        self.assertFalse(can.configured(NORMAL.replace("ERROR-ACTIVE", "BUS-OFF"), "normal-ack"))
        self.assertFalse(can.configured("2: can0: <UP> bitrate 250000 restart-ms 100", "normal-ack"))

    def test_explicit_normal_and_check(self):
        with patch.object(can, "run", side_effect=[DOWN, "", "", NORMAL]) as run:
            can.main(mode="normal-ack")
            calls = [x.args for x in run.call_args_list]
            self.assertIn(("link", "set", "dev", "can0", "type", "can", "bitrate", "250000", "listen-only", "off", "restart-ms", "100"), calls)
            self.assertFalse(any("send" in arg for call in calls for arg in call))
        with patch.object(can, "run", return_value=NORMAL) as run:
            can.main(check_only=True, mode="normal-ack")
            self.assertEqual(run.call_count, 1)

    def test_invalid_mode_fails_before_ip(self):
        with patch.object(can, "run") as run:
            with self.assertRaises(ValueError):
                can.main(mode="normal")
            run.assert_not_called()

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
