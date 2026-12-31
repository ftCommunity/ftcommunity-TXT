#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CGI JSON API for the TXT Web Cockpit IO controls.
Talks to txt_io_daemon.py over /tmp/txt_io_daemon.sock and spawns the daemon
on demand when the user clicks "Connect IO".
"""

import glob
import json
import os
import socket
import subprocess
import sys
import time

SOCK_PATH = "/tmp/txt_io_daemon.sock"
DAEMON_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "txt_io_daemon.py")


def _respond(obj):
    sys.stdout.write("Content-Type: application/json\r\n")
    sys.stdout.write("Cache-Control: no-store\r\n\r\n")
    sys.stdout.write(json.dumps(obj))
    sys.stdout.flush()


def _call_daemon(payload, timeout=2.5):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(SOCK_PATH)
    try:
        s.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf.decode("utf-8"))
    finally:
        s.close()


def _ensure_daemon():
    try:
        return _call_daemon({"action": "state"}, timeout=1.0)
    except Exception:
        pass

    # Spawn detached background daemon
    subprocess.Popen(
        [sys.executable, DAEMON_PATH],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )

    # Wait up to 4 seconds for daemon socket to come up
    deadline = time.monotonic() + 4.0
    while time.monotonic() < deadline:
        time.sleep(0.15)
        try:
            return _call_daemon({"action": "state"}, timeout=1.5)
        except Exception:
            continue
    return {"ok": False, "connected": False, "error": "IO daemon startup timeout"}


def main():
    method = os.environ.get("REQUEST_METHOD", "GET").upper()
    req = {"action": "status"}

    if method == "POST":
        try:
            length = int(os.environ.get("CONTENT_LENGTH", "0") or "0")
        except ValueError:
            length = 0
        if 0 < length <= 65536:
            try:
                raw = sys.stdin.buffer.read(length)
                req = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                _respond({"ok": False, "error": f"invalid json: {exc}"})
                return

    action = req.get("action", "status")

    if action == "status":
        # Lightweight check without starting ftrobopy
        cam = bool(glob.glob("/dev/video*"))
        try:
            res = _call_daemon({"action": "state"}, timeout=0.8)
            res["camera"] = cam
            _respond(res)
        except Exception:
            _respond({"ok": True, "connected": False, "camera": cam})
        return

    if action == "connect":
        _respond(_ensure_daemon())
        return

    try:
        res = _call_daemon(req, timeout=2.5)
        _respond(res)
    except Exception as exc:
        _respond({
            "ok": False,
            "connected": False,
            "camera": bool(glob.glob("/dev/video*")),
            "error": str(exc),
        })


if __name__ == "__main__":
    main()
