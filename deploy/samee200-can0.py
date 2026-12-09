#!/usr/bin/python3
"""Configure can0 for laboratory reception; application sends no CAN frames."""
import argparse
import re
import subprocess
import sys
import time

IP = "/usr/sbin/ip"


def run(*args):
    return subprocess.run([IP, *args], check=True, capture_output=True, text=True).stdout


def configured(output, mode="listen-only", *, require_up=True):
    if mode not in ("listen-only", "normal-ack"):
        raise ValueError("unsupported CAN mode")
    lines = output.upper()
    first = lines.splitlines()[0] if lines else ""
    if not re.match(r"\s*\d+:\s+CAN0(?:@[^:]+)?:\s+<[^>]*>", first):
        return False
    match = re.search(r"\bCAN\s+(?:<([^>]*)>\s+)?STATE\s+(ERROR-ACTIVE|ERROR-WARNING|ERROR-PASSIVE|STOPPED|BUS-OFF)(?:\s+\(([^)]*)\))?\s+RESTART-MS\b", lines)
    if not match:
        return False
    flag_text = match.group(1) or match.group(3) or ""
    if flag_text.startswith("BERR-COUNTER "):
        flag_text = ""
    flags = {flag.strip() for flag in flag_text.split(",") if flag.strip()}
    expected_flags = {"LISTEN-ONLY"} if mode == "listen-only" else set()
    restart = "0" if mode == "listen-only" else "100"
    operational = (bool(re.search(r"<[^>]*\bUP\b[^>]*>", first))
                   and match.group(2) in ("ERROR-ACTIVE", "ERROR-WARNING", "ERROR-PASSIVE"))
    return ((not require_up or operational)
            and flags == expected_flags
            and bool(re.search(r"\bBITRATE\s+250000\b", lines))
            and bool(re.search(r"\bRESTART-MS\s+" + restart + r"\b", lines)))


def main(check_only=False, mode="listen-only", *, check_config=False):
    if check_only and check_config:
        raise ValueError("--check and --check-config cannot be combined")
    if mode not in ("listen-only", "normal-ack"):
        raise ValueError("unsupported CAN mode")
    listen, restart = ("on", "0") if mode == "listen-only" else ("off", "100")
    print(f"can0 requested: bitrate=250000 mode={mode} restart-ms={restart}", flush=True)
    for attempt in range(30):
        try:
            state = run("-details", "link", "show", "dev", "can0")
            break
        except subprocess.CalledProcessError:
            if attempt == 29:
                raise RuntimeError("can0 did not appear within 30 seconds")
            time.sleep(1)
    if configured(state, mode, require_up=not check_config):
        print("can0 configuration validation: OK (operational state not checked)" if check_config
              else "can0 validation: OK", flush=True)
        return
    if check_only or check_config:
        raise RuntimeError("can0 does not match requested configuration" if check_config
                           else "can0 does not match requested mode")
    if re.search(r"<[^>]*\bUP\b[^>]*>", state.splitlines()[0], re.I):
        run("link", "set", "dev", "can0", "down")
    run("link", "set", "dev", "can0", "type", "can", "bitrate", "250000", "listen-only", listen, "restart-ms", restart)
    run("link", "set", "dev", "can0", "up")
    if not configured(run("-details", "link", "show", "dev", "can0"), mode):
        raise RuntimeError("can0 verification failed")
    print("can0 validation: OK", flush=True)


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        checks = parser.add_mutually_exclusive_group()
        checks.add_argument("--check", action="store_true", help="verify configuration and operational state")
        checks.add_argument("--check-config", action="store_true", help="verify configuration without requiring UP")
        parser.add_argument("--mode", choices=("listen-only", "normal-ack"), default="listen-only",
                            help="normal-ack requires explicit selection and permits CAN ACK")
        args = parser.parse_args()
        main(check_only=args.check, mode=args.mode, check_config=args.check_config)
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
        print(f"samee200-can0: {exc}", file=sys.stderr)
        sys.exit(1)
