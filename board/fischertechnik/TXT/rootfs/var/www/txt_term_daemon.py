#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
On-demand Web Terminal PTY daemon for the fischertechnik TXT.

Listens on HTTP port 8089 and provides:
  - GET  /health           -> daemon status
  - POST /start            -> spawn a new PTY shell session (returns sid)
  - GET  /stream?sid=...   -> Server-Sent Events stream of base64 PTY output
  - POST /input            -> send keyboard input (utf-8 text or base64) to PTY
  - POST /resize           -> resize PTY (TIOCSWINSZ)
  - POST /close            -> terminate PTY session

Automatically cleans up orphaned sessions and exits after IDLE_TIMEOUT_SEC
with no active sessions so idle CPU/RAM usage stays at zero.
"""

import base64
import collections
import fcntl
import json
import os
import pty
import select
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTTP_PORT = 8089
IDLE_TIMEOUT_SEC = 60.0
ORPHAN_SESSION_TIMEOUT_SEC = 35.0
MAX_SESSIONS = 6
MAX_BACKLOG_CHUNKS = 200


class PtySession:
    def __init__(self, sid, cols=80, rows=24):
        self.sid = sid
        self.cols = max(20, min(300, int(cols)))
        self.rows = max(5, min(120, int(rows)))
        self.master_fd, slave_fd = pty.openpty()
        self._set_winsize(self.master_fd, self.rows, self.cols)

        env = {
            "TERM": "xterm-256color",
            "HOME": "/home/ftc",
            "USER": "ftc",
            "LOGNAME": "ftc",
            "SHELL": "/bin/sh",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "PYTHONPATH": "/opt/ftc",
            "DISPLAY": ":0",
            "EDITOR": "/bin/vi",
            "LANG": "C.UTF-8",
            "PS1": r"\[\033[1;32m\]\u@\h\[\033[0m\]:\[\033[1;34m\]\w\[\033[0m\]\$ ",
        }

        def _preexec():
            os.setsid()
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
            os.umask(0o022)

        cwd = "/home/ftc" if os.path.isdir("/home/ftc") else "/"
        self.proc = subprocess.Popen(
            ["/bin/sh", "-i"],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            cwd=cwd,
            env=env,
            preexec_fn=_preexec,
            close_fds=True,
        )
        os.close(slave_fd)

        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.chunks = collections.deque(maxlen=MAX_BACKLOG_CHUNKS)
        self.next_seq = 0
        self.closed = False
        self.exit_code = None
        self.stream_clients = 0
        self.last_activity = time.monotonic()

        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    @staticmethod
    def _set_winsize(fd, rows, cols):
        try:
            winsize = struct.pack("HHHH", rows, cols, 0, 0)
            fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
        except OSError:
            pass

    def resize(self, cols, rows):
        cols = max(20, min(300, int(cols)))
        rows = max(5, min(120, int(rows)))
        with self.lock:
            self.cols = cols
            self.rows = rows
            self.last_activity = time.monotonic()
            if not self.closed and self.master_fd is not None:
                self._set_winsize(self.master_fd, rows, cols)
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGWINCH)
                except OSError:
                    pass

    def write(self, data_bytes):
        with self.lock:
            self.last_activity = time.monotonic()
            if self.closed or self.master_fd is None:
                return False
            fd = self.master_fd
        try:
            view = memoryview(data_bytes)
            total = 0
            while total < len(data_bytes):
                n = os.write(fd, view[total:])
                if n <= 0:
                    break
                total += n
            return True
        except OSError:
            return False

    def _read_loop(self):
        try:
            while True:
                fd = self.master_fd
                if fd is None or self.closed:
                    break
                try:
                    rlist, _, _ = select.select([fd], [], [], 0.5)
                except (OSError, ValueError):
                    break
                if not rlist:
                    if self.proc.poll() is not None:
                        break
                    continue
                try:
                    data = os.read(fd, 4096)
                except OSError:
                    break
                if not data:
                    break
                b64 = base64.b64encode(data).decode("ascii")
                with self.cond:
                    self.chunks.append((self.next_seq, b64))
                    self.next_seq += 1
                    self.last_activity = time.monotonic()
                    self.cond.notify_all()
        finally:
            code = self.proc.poll()
            if code is None:
                try:
                    code = self.proc.wait(timeout=0.5)
                except Exception:
                    code = -1
            with self.cond:
                self.exit_code = code
                self.closed = True
                if self.master_fd is not None:
                    try:
                        os.close(self.master_fd)
                    except OSError:
                        pass
                    self.master_fd = None
                self.cond.notify_all()

    def close(self):
        with self.cond:
            was_closed = self.closed
            self.closed = True
            fd = self.master_fd
            self.master_fd = None
            self.cond.notify_all()

        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

        if not was_closed and self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGHUP)
            except OSError:
                pass
            try:
                self.proc.wait(timeout=0.8)
            except Exception:
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except OSError:
                    pass
                try:
                    self.proc.wait(timeout=0.5)
                except Exception:
                    pass


class SessionManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.sessions = {}
        self.last_activity = time.monotonic()

    def touch(self):
        with self.lock:
            self.last_activity = time.monotonic()

    def create(self, cols=80, rows=24):
        with self.lock:
            self.last_activity = time.monotonic()
            # Drop closed sessions first
            for sid in [k for k, v in self.sessions.items() if v.closed]:
                self.sessions.pop(sid, None)
            if len(self.sessions) >= MAX_SESSIONS:
                # Evict oldest session
                oldest_sid = min(
                    self.sessions, key=lambda k: self.sessions[k].last_activity
                )
                old = self.sessions.pop(oldest_sid)
                threading.Thread(target=old.close, daemon=True).start()
            sid = uuid.uuid4().hex[:16]
            sess = PtySession(sid, cols=cols, rows=rows)
            self.sessions[sid] = sess
            return sess

    def get(self, sid):
        with self.lock:
            self.last_activity = time.monotonic()
            return self.sessions.get(sid)

    def remove(self, sid):
        with self.lock:
            self.last_activity = time.monotonic()
            sess = self.sessions.pop(sid, None)
        if sess is not None:
            sess.close()
        return sess is not None

    def cleanup_orphans(self):
        now = time.monotonic()
        to_close = []
        with self.lock:
            for sid, sess in list(self.sessions.items()):
                if sess.closed and (now - sess.last_activity) > 10.0:
                    self.sessions.pop(sid, None)
                elif (
                    sess.stream_clients <= 0
                    and (now - sess.last_activity) > ORPHAN_SESSION_TIMEOUT_SEC
                ):
                    self.sessions.pop(sid, None)
                    to_close.append(sess)
            active_count = len(self.sessions)
            idle_for = now - self.last_activity
        for sess in to_close:
            sess.close()
        return active_count, idle_for

    def close_all(self):
        with self.lock:
            all_sess = list(self.sessions.values())
            self.sessions.clear()
        for sess in all_sess:
            sess.close()


MANAGER = SessionManager()


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class TermRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return

    def _send_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 262144:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(204)
        self._send_cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        MANAGER.touch()

        if parsed.path == "/health":
            with MANAGER.lock:
                count = len(MANAGER.sessions)
            self._send_json({"ok": True, "sessions": count})
            return

        if parsed.path == "/stream":
            qs = urllib.parse.parse_qs(parsed.query)
            sid = (qs.get("sid") or [""])[0]
            sess = MANAGER.get(sid)
            if sess is None:
                self._send_json({"ok": False, "error": "unknown session"}, status=404)
                return

            self.send_response(200)
            self._send_cors()
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            seq = 0
            with sess.cond:
                sess.stream_clients += 1
                sess.last_activity = time.monotonic()

            try:
                while True:
                    batch = []
                    closed = False
                    exit_code = None
                    with sess.cond:
                        for c_seq, b64 in sess.chunks:
                            if c_seq >= seq:
                                batch.append((c_seq, b64))
                        if batch:
                            seq = batch[-1][0] + 1
                        elif sess.closed:
                            closed = True
                            exit_code = sess.exit_code
                        else:
                            sess.cond.wait(timeout=15.0)
                            for c_seq, b64 in sess.chunks:
                                if c_seq >= seq:
                                    batch.append((c_seq, b64))
                            if batch:
                                seq = batch[-1][0] + 1
                            elif sess.closed:
                                closed = True
                                exit_code = sess.exit_code

                    if batch:
                        for _, b64 in batch:
                            msg = f'data: {{"d":"{b64}"}}\n\n'.encode("ascii")
                            self.wfile.write(msg)
                        self.wfile.flush()
                    elif closed:
                        msg = (
                            f"event: exit\n"
                            f'data: {{"code":{exit_code if exit_code is not None else 0}}}\n\n'
                        ).encode("ascii")
                        self.wfile.write(msg)
                        self.wfile.flush()
                        break
                    else:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        MANAGER.touch()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with sess.cond:
                    sess.stream_clients = max(0, sess.stream_clients - 1)
                    sess.last_activity = time.monotonic()
            return

        self._send_json({"ok": False, "error": "not found"}, status=404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        MANAGER.touch()
        try:
            body = self._read_json()
        except Exception as exc:
            self._send_json({"ok": False, "error": f"invalid json: {exc}"}, status=400)
            return

        if parsed.path == "/start":
            cols = body.get("cols", 80)
            rows = body.get("rows", 24)
            try:
                sess = MANAGER.create(cols=cols, rows=rows)
                self._send_json({
                    "ok": True,
                    "sid": sess.sid,
                    "cols": sess.cols,
                    "rows": sess.rows,
                })
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=500)
            return

        if parsed.path == "/input":
            sid = body.get("sid", "")
            sess = MANAGER.get(sid)
            if sess is None or sess.closed:
                self._send_json({"ok": False, "error": "session closed"}, status=404)
                return
            if "b64" in body:
                try:
                    raw = base64.b64decode(body["b64"])
                except Exception:
                    self._send_json({"ok": False, "error": "invalid base64"}, status=400)
                    return
            else:
                raw = str(body.get("data", "")).encode("utf-8")
            ok = sess.write(raw) if raw else True
            self._send_json({"ok": ok})
            return

        if parsed.path == "/resize":
            sid = body.get("sid", "")
            sess = MANAGER.get(sid)
            if sess is None or sess.closed:
                self._send_json({"ok": False, "error": "session closed"}, status=404)
                return
            sess.resize(body.get("cols", 80), body.get("rows", 24))
            self._send_json({"ok": True, "cols": sess.cols, "rows": sess.rows})
            return

        if parsed.path == "/close":
            sid = body.get("sid", "")
            MANAGER.remove(sid)
            self._send_json({"ok": True})
            return

        self._send_json({"ok": False, "error": "not found"}, status=404)


def main():
    try:
        server = ReusableThreadingHTTPServer(("0.0.0.0", HTTP_PORT), TermRequestHandler)
    except OSError:
        # Already running
        sys.exit(0)

    stop_event = threading.Event()

    def _shutdown(signum=None, frame=None):
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    def _watchdog():
        while not stop_event.wait(5.0):
            active, idle_for = MANAGER.cleanup_orphans()
            if active == 0 and idle_for > IDLE_TIMEOUT_SEC:
                _shutdown()
                break

    threading.Thread(target=_watchdog, daemon=True).start()

    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        MANAGER.close_all()
        server.server_close()


if __name__ == "__main__":
    main()
