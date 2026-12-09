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


def configured(output, mode="listen-only"):
    if mode not in ("listen-only", "normal-ack"):
        raise ValueError("unsupported CAN mode")
    lines = output.upper()
    first = lines.splitlines()[0] if lines else ""
    match = re.search(r"\bCAN\s+(?:<([^>]*)>\s+)?STATE\s+(?:ERROR-ACTIVE|ERROR-WARNING|ERROR-PASSIVE)(?:\s+\(([^)]*)\))?\s+RESTART-MS\b", lines)
    if not match:
        return False
    flag_text = match.group(1) or match.group(2) or ""
    if flag_text.startswith("BERR-COUNTER "):
        flag_text = ""
    flags = {flag.strip() for flag in flag_text.split(",") if flag.strip()}
    expected_flags = {"LISTEN-ONLY"} if mode == "listen-only" else set()
    restart = "0" if mode == "listen-only" else "100"
    return (bool(re.search(r"<[^>]*\bUP\b[^>]*>", first))
            and flags == expected_flags
            and bool(re.search(r"\bBITRATE\s+250000\b", lines))
            and bool(re.search(r"\bRESTART-MS\s+" + restart + r"\b", lines)))


def main(check_only=False, mode="listen-only"):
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
    if configured(state, mode):
        print("can0 validation: OK", flush=True)
        return
    if check_only:
        raise RuntimeError("can0 does not match requested mode")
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
        parser.add_argument("--check", action="store_true", help="only verify the requested mode")
        parser.add_argument("--mode", choices=("listen-only", "normal-ack"), default="listen-only",
                            help="normal-ack requires explicit selection and permits CAN ACK")
        args = parser.parse_args()
        main(check_only=args.check, mode=args.mode)
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
        print(f"samee200-can0: {exc}", file=sys.stderr)
        sys.exit(1)
