import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("samee_can0", Path(__file__).resolve().parents[1] / "deploy/samee200-can0.py")
can = importlib.util.module_from_spec(spec)
spec.loader.exec_module(can)

GOOD = "2: can0: <NOARP,UP,LOWER_UP> mtu 16\n    can state ERROR-ACTIVE (LISTEN-ONLY) restart-ms 0\n      bitrate 250000 sample-point 0.875\n"
DOWN = GOOD.replace("NOARP,UP,LOWER_UP", "NOARP")
NORMAL = GOOD.replace("(LISTEN-ONLY) restart-ms 0", "restart-ms 100")


class CanSetupTests(unittest.TestCase):
    def test_both_units_use_same_explicit_mode_and_repository_helper(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("samee200-can0.service", "samee200-j1939.service"):
            unit = (root / "deploy" / name).read_text(encoding="utf-8")
            self.assertIn("Environment=SAMEE200_CAN_MODE=listen-only", unit)
            self.assertIn("EnvironmentFile=-/etc/samee200-j1939/can.env", unit)
            self.assertIn("/home/pi/SAMEE200-PANELES/scr/deploy/samee200-can0.py", unit)
            self.assertIn("--mode ${SAMEE200_CAN_MODE}", unit)
            self.assertNotIn("/usr/local/libexec/samee200-can0.py", unit)
        candidate = json.loads((root / "deploy/samee200-engine.example.json").read_text(encoding="utf-8"))
        self.assertEqual(candidate["signal_sources"], {"engine_speed": 234})
        self.assertTrue(candidate["database"].startswith("/var/lib/samee200-j1939/"))

    def test_check_config_modes_states_are_read_only(self):
        linux_stopped = "3: can0: <NOARP,ECHO> mtu 16 state DOWN\n    can <LISTEN-ONLY> state STOPPED restart-ms 0\n      bitrate 250000 sample-point 0.875\n"
        with patch.object(can, "run", return_value=linux_stopped) as run:
            can.main(check_config=True)
            run.assert_called_once_with("-details", "link", "show", "dev", "can0")
        for mode, up in (("listen-only", GOOD), ("normal-ack", NORMAL)):
            for state in ("STOPPED", "ERROR-ACTIVE", "ERROR-WARNING", "ERROR-PASSIVE", "BUS-OFF"):
                for is_up in (False, True):
                    sample = up.replace("ERROR-ACTIVE", state)
                    if not is_up:
                        sample = sample.replace("NOARP,UP,LOWER_UP", "NOARP")
                    with self.subTest(mode=mode, state=state, up=is_up), patch.object(can, "run", return_value=sample) as run:
                        can.main(mode=mode, check_config=True)
                        run.assert_called_once_with("-details", "link", "show", "dev", "can0")
                        self.assertEqual(can.configured(sample, mode), is_up and state in ("ERROR-ACTIVE", "ERROR-WARNING", "ERROR-PASSIVE"))

    def test_check_config_rejects_mismatch_and_malformed_without_changes(self):
        stopped = DOWN.replace("ERROR-ACTIVE", "STOPPED")
        bad = [stopped.replace("LISTEN-ONLY", "LOOPBACK"), stopped.replace("250000", "500000"),
               stopped.replace("restart-ms 0", "restart-ms 100"), stopped.replace("can0", "can1"),
               stopped.replace("STOPPED", "UNKNOWN"), "", "can state STOPPED restart-ms 0 bitrate 250000"]
        for sample in bad:
            with self.subTest(sample=sample), patch.object(can, "run", return_value=sample) as run:
                with self.assertRaises(RuntimeError):
                    can.main(check_config=True)
                self.assertEqual(run.call_count, 1)
        with patch.object(can, "run", return_value=stopped) as run:
            with self.assertRaises(RuntimeError):
                can.main(mode="normal-ack", check_config=True)
            self.assertEqual(run.call_count, 1)

    def test_read_only_checks_missing_interface_and_incompatible_arguments(self):
        with patch.object(can, "run", side_effect=subprocess.CalledProcessError(1, "ip")), patch.object(can.time, "sleep"):
            with self.assertRaises(RuntimeError):
                can.main(check_config=True)
        with patch.object(can, "run") as run:
            with self.assertRaises(ValueError):
                can.main(check_only=True, check_config=True)
            run.assert_not_called()
        result = subprocess.run([sys.executable, str(Path(can.__file__)), "--check", "--check-config"], capture_output=True)
        self.assertEqual(result.returncode, 2)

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
