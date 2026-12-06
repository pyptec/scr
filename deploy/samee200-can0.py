#!/usr/bin/python3
"""Configure can0 for passive laboratory reception; never send CAN frames."""
import re
import subprocess
import sys
import time

IP = "/usr/sbin/ip"


def run(*args):
    return subprocess.run([IP, *args], check=True, capture_output=True, text=True).stdout


def configured(output):
    lines = output.upper()
    first = lines.splitlines()[0] if lines else ""
    return (bool(re.search(r"<[^>]*\bUP\b[^>]*>", first))
            and bool(re.search(r"\bLISTEN-ONLY\b", lines))
            and bool(re.search(r"\bBITRATE\s+250000\b", lines))
            and bool(re.search(r"\bRESTART-MS\s+0\b", lines)))


def main(check_only=False):
    for attempt in range(30):
        try:
            state = run("-details", "link", "show", "dev", "can0")
            break
        except subprocess.CalledProcessError:
            if attempt == 29:
                raise RuntimeError("can0 did not appear within 30 seconds")
            time.sleep(1)
    if configured(state):
        return
    if check_only:
        raise RuntimeError("can0 is not configured for passive reception")
    if re.search(r"<[^>]*\bUP\b[^>]*>", state.splitlines()[0], re.I):
        run("link", "set", "dev", "can0", "down")
    run("link", "set", "dev", "can0", "type", "can", "bitrate", "250000", "listen-only", "on", "restart-ms", "0")
    run("link", "set", "dev", "can0", "up")
    if not configured(run("-details", "link", "show", "dev", "can0")):
        raise RuntimeError("can0 verification failed")


if __name__ == "__main__":
    try:
        if sys.argv[1:] not in ([], ["--check"]):
            raise RuntimeError("unsupported arguments")
        main(check_only=bool(sys.argv[1:]))
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        print(f"samee200-can0: {exc}", file=sys.stderr)
        sys.exit(1)
