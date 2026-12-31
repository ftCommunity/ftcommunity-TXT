#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
On-demand TXT IO bridge daemon for the Web Cockpit.

Provides:
  1. UNIX socket (/tmp/txt_io_daemon.sock) for txt_io_api.py startup/health checks
  2. Built-in zero-fork HTTP/SSE server on port 8088:
       - GET  /events  -> Server-Sent Events (pushes state immediately on change)
       - POST /api     -> instant (<10 ms) motor/output/input/counter commands

Automatically stops all outputs and exits after IDLE_TIMEOUT_SEC with no
active SSE clients or requests.
"""

import glob
import json
import os
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SOCK_PATH = "/tmp/txt_io_daemon.sock"
HTTP_PORT = 8088
IDLE_TIMEOUT_SEC = 15.0

INPUT_MODE_MAP = {
    "switch": (1, 1),      # C_SWITCH / C_DIGITAL
    "resistor": (1, 0),    # C_RESISTOR / C_ANALOG
    "voltage": (0, 0),     # C_VOLTAGE / C_ANALOG
    "ultrasonic": (3, 0),  # C_ULTRASONIC / C_ANALOG
}


class TxtIoBridge:
    def __init__(self):
        import ftrobopy

        self.lock = threading.Lock()
        self.txt = ftrobopy.ftrobopy("auto", update_interval=0.025)
        self.input_modes = ["switch"] * 8
        self.motor_mode = [True, True, True, True]
        self.pwm = [0] * 8
        self._apply_config()

    def _apply_config(self):
        M = [
            self.txt.C_MOTOR if is_m else self.txt.C_OUTPUT
            for is_m in self.motor_mode
        ]
        I = [INPUT_MODE_MAP.get(m, (1, 1)) for m in self.input_modes]
        self.txt.setConfig(M, I)
        self.txt.updateConfig()

    def stop_all(self):
        for i in range(8):
            self.pwm[i] = 0
            self.txt.setPwm(i, 0)

    def set_output_mode(self, use_motors):
        flag = bool(use_motors)
        if any(m != flag for m in self.motor_mode):
            self.stop_all()
            self.motor_mode = [flag, flag, flag, flag]
            self._apply_config()

    def set_motor(self, motor_num, speed):
        idx = int(motor_num) - 1
        if not (0 <= idx < 4):
            raise ValueError("motor must be 1..4")
        if not self.motor_mode[idx]:
            self.motor_mode[idx] = True
            self._apply_config()
        spd = max(-512, min(512, int(speed)))
        o_a = idx * 2
        o_b = idx * 2 + 1
        if spd > 0:
            self.pwm[o_a] = spd
            self.pwm[o_b] = 0
        elif spd < 0:
            self.pwm[o_a] = 0
            self.pwm[o_b] = -spd
        else:
            self.pwm[o_a] = 0
            self.pwm[o_b] = 0
        self.txt.setPwm(o_a, self.pwm[o_a])
        self.txt.setPwm(o_b, self.pwm[o_b])

    def set_output(self, out_num, value):
        idx = int(out_num) - 1
        if not (0 <= idx < 8):
            raise ValueError("output must be 1..8")
        m_idx = idx // 2
        if self.motor_mode[m_idx]:
            self.motor_mode[m_idx] = False
            self._apply_config()
        val = max(0, min(512, int(value)))
        self.pwm[idx] = val
        self.txt.setPwm(idx, val)

    def set_input_mode(self, inp_num, mode):
        idx = int(inp_num) - 1
        if not (0 <= idx < 8):
            raise ValueError("input must be 1..8")
        if mode not in INPUT_MODE_MAP:
            raise ValueError("invalid input mode")
        if self.input_modes[idx] != mode:
            self.input_modes[idx] = mode
            self._apply_config()

    def reset_counter(self, cnt_num):
        idx = int(cnt_num) - 1
        if not (0 <= idx < 4):
            raise ValueError("counter must be 1..4")
        self.txt.incrCounterCmdId(idx)

    def get_state(self):
        inputs = list(self.txt.getCurrentInput() or [0] * 8)[:8]
        counters = list(self.txt.getCurrentCounterValue() or [0] * 4)[:4]
        motors = []
        for i in range(4):
            a, b = self.pwm[i * 2], self.pwm[i * 2 + 1]
            motors.append(a if a > 0 else (-b if b > 0 else 0))
        return {
            "connected": True,
            "http_port": HTTP_PORT,
            "inputs": inputs,
            "input_modes": list(self.input_modes),
            "counters": counters,
            "pwm": list(self.pwm),
            "motors": motors,
            "motor_mode": all(self.motor_mode),
            "camera": bool(glob.glob("/dev/video*")),
        }

    def handle_action(self, req):
        action = req.get("action", "state")
        with self.lock:
            resp = {"ok": True}
            if action == "state":
                resp.update(self.get_state())
            elif action == "set_motor":
                self.set_motor(req.get("motor", 1), req.get("speed", 0))
                resp.update(self.get_state())
            elif action == "set_output":
                self.set_output(req.get("output", 1), req.get("pwm", 0))
                resp.update(self.get_state())
            elif action == "set_output_mode":
                self.set_output_mode(req.get("motor_mode", True))
                resp.update(self.get_state())
            elif action == "set_input_mode":
                self.set_input_mode(req.get("input", 1), req.get("mode", "switch"))
                resp.update(self.get_state())
            elif action == "reset_counter":
                self.reset_counter(req.get("counter", 1))
                resp.update(self.get_state())
            elif action == "stop_all":
                self.stop_all()
                resp.update(self.get_state())
            elif action == "disconnect":
                self.stop_all()
                resp["connected"] = False
                return resp, True
            else:
                return {"ok": False, "error": "unknown action"}, False
            return resp, False

    def close(self):
        with self.lock:
            try:
                self.stop_all()
                time.sleep(0.05)
                self.txt.stopOnline()
            except Exception:
                pass


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    if os.path.exists(SOCK_PATH):
        try:
            os.unlink(SOCK_PATH)
        except OSError:
            pass

    bridge = TxtIoBridge()
    state_lock = threading.Lock()
    shared = {
        "running": True,
        "last_activity": time.monotonic(),
        "sse_clients": 0,
    }

    def touch():
        with state_lock:
            shared["last_activity"] = time.monotonic()

    def stop_daemon():
        with state_lock:
            shared["running"] = False

    class IoHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            pass  # keep silent

        def _cors_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")

        def do_OPTIONS(self):
            touch()
            self.send_response(204)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            touch()
            if self.path.startswith("/events"):
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                with state_lock:
                    shared["sse_clients"] += 1
                last_payload = None
                last_send = 0.0
                try:
                    while shared["running"]:
                        touch()
                        with bridge.lock:
                            st = bridge.get_state()
                        payload = json.dumps(st, separators=(",", ":"))
                        now = time.monotonic()
                        if payload != last_payload:
                            msg = f"data: {payload}\n\n".encode("utf-8")
                            self.wfile.write(msg)
                            self.wfile.flush()
                            last_payload = payload
                            last_send = now
                        elif (now - last_send) >= 2.0:
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                            last_send = now
                        time.sleep(0.08)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with state_lock:
                        shared["sse_clients"] = max(0, shared["sse_clients"] - 1)
                        shared["last_activity"] = time.monotonic()
                return

            if self.path.startswith("/api"):
                with bridge.lock:
                    st = bridge.get_state()
                body = json.dumps({"ok": True, **st}).encode("utf-8")
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            touch()
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if 0 < length <= 65536 else b"{}"
            try:
                req = json.loads(raw.decode("utf-8"))
                resp, should_stop = bridge.handle_action(req)
            except Exception as exc:
                resp, should_stop = {"ok": False, "error": str(exc)}, False

            body = json.dumps(resp, separators=(",", ":")).encode("utf-8")
            self.send_response(200)
            self._cors_headers()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            if should_stop:
                stop_daemon()

    http_srv = ReusableHTTPServer(("0.0.0.0", HTTP_PORT), IoHTTPHandler)
    http_thread = threading.Thread(target=http_srv.serve_forever, daemon=True)
    http_thread.start()

    unix_srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    unix_srv.bind(SOCK_PATH)
    os.chmod(SOCK_PATH, 0o660)
    unix_srv.listen(8)
    unix_srv.settimeout(0.5)

    def _sig(_s, _f):
        stop_daemon()

    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)

    try:
        while shared["running"]:
            with state_lock:
                idle_sec = time.monotonic() - shared["last_activity"]
                active_sse = shared["sse_clients"]
            if active_sse == 0 and idle_sec > IDLE_TIMEOUT_SEC:
                break

            try:
                conn, _ = unix_srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            touch()
            try:
                conn.settimeout(2.0)
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                    if len(data) > 65536:
                        break
                req = json.loads(data.decode("utf-8"))
                resp, should_stop = bridge.handle_action(req)
                conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                if should_stop:
                    stop_daemon()
            except Exception as exc:
                try:
                    conn.sendall(
                        (json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8")
                    )
                except Exception:
                    pass
            finally:
                conn.close()
    finally:
        stop_daemon()
        try:
            http_srv.shutdown()
            http_srv.server_close()
        except Exception:
            pass
        bridge.close()
        try:
            unix_srv.close()
        except Exception:
            pass
        try:
            if os.path.exists(SOCK_PATH):
                os.unlink(SOCK_PATH)
        except OSError:
            pass


if __name__ == "__main__":
    main()
