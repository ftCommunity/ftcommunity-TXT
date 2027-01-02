#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CGI launcher for the on-demand TXT Web Terminal daemon (port 8089).
Ensures txt_term_daemon.py is running and returns its connection info.
"""

import json
import os
import subprocess
import sys
import time
import urllib.request

DAEMON_PORT = 8089
HEALTH_URL = f"http://127.0.0.1:{DAEMON_PORT}/health"
DAEMON_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "txt_term_daemon.py"
)


def _respond(obj):
    sys.stdout.write("Content-Type: application/json\r\n")
    sys.stdout.write("Cache-Control: no-store\r\n\r\n")
    sys.stdout.write(json.dumps(obj))
    sys.stdout.flush()


def _check_health(timeout=0.6):
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    return None


def main():
    info = _check_health(timeout=0.6)
    if info and info.get("ok"):
        _respond({"ok": True, "port": DAEMON_PORT, "sessions": info.get("sessions", 0)})
        return

    subprocess.Popen(
        [sys.executable, DAEMON_PATH],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )

    deadline = time.monotonic() + 4.0
    while time.monotonic() < deadline:
        time.sleep(0.15)
        info = _check_health(timeout=0.8)
        if info and info.get("ok"):
            _respond(
                {"ok": True, "port": DAEMON_PORT, "sessions": info.get("sessions", 0)}
            )
            return

    _respond({"ok": False, "error": "Terminal daemon startup timeout"})


if __name__ == "__main__":
    main()
