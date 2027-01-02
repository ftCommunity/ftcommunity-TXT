#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Remote touch/mouse input injector for TXT Screenshare.

Accepts JSON via HTTP POST:
  {"action": "tap", "x": 120, "y": 160}
  {"action": "drag", "points": [[120, 260], [120, 200], [120, 120]]}
Uses X11 XTest (libXtst.so.6) on DISPLAY=:0 so clicks and swipes work
seamlessly without root privileges.
"""

import ctypes
import json
import os
import sys
import time

FB_WIDTH = 240
FB_HEIGHT = 320


def _clamp(val, hi):
    return max(0, min(hi - 1, int(round(val))))


def _respond(ok, msg="ok"):
    body = json.dumps({"ok": ok, "msg": msg})
    sys.stdout.write("Content-Type: application/json\r\n")
    sys.stdout.write("Cache-Control: no-store\r\n\r\n")
    sys.stdout.write(body)
    sys.stdout.flush()


def _inject_xtest(action, data):
    x11 = ctypes.CDLL("libX11.so.6")
    xtst = ctypes.CDLL("libXtst.so.6")

    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

    xtst.XTestFakeMotionEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_ulong,
    ]
    xtst.XTestFakeButtonEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_ulong,
    ]

    dpy = x11.XOpenDisplay(b":0")
    if not dpy:
        return False, "Cannot open X display :0"

    try:
        if action == "tap":
            x = _clamp(data.get("x", 0), FB_WIDTH)
            y = _clamp(data.get("y", 0), FB_HEIGHT)
            xtst.XTestFakeMotionEvent(dpy, -1, x, y, 0)
            xtst.XTestFakeButtonEvent(dpy, 1, 1, 0)
            x11.XFlush(dpy)
            time.sleep(0.035)
            xtst.XTestFakeButtonEvent(dpy, 1, 0, 0)
            x11.XFlush(dpy)
            return True, "tap"

        if action == "drag":
            pts = data.get("points", [])
            if not pts or len(pts) < 2:
                return False, "drag needs >= 2 points"
            # Limit to 40 points so a swipe stays fast and responsive
            if len(pts) > 40:
                step = (len(pts) - 1) / 39.0
                pts = [pts[int(round(i * step))] for i in range(40)]

            x0 = _clamp(pts[0][0], FB_WIDTH)
            y0 = _clamp(pts[0][1], FB_HEIGHT)
            xtst.XTestFakeMotionEvent(dpy, -1, x0, y0, 0)
            xtst.XTestFakeButtonEvent(dpy, 1, 1, 0)
            x11.XFlush(dpy)
            time.sleep(0.015)

            for p in pts[1:]:
                xi = _clamp(p[0], FB_WIDTH)
                yi = _clamp(p[1], FB_HEIGHT)
                xtst.XTestFakeMotionEvent(dpy, -1, xi, yi, 0)
                x11.XFlush(dpy)
                time.sleep(0.012)

            xtst.XTestFakeButtonEvent(dpy, 1, 0, 0)
            x11.XFlush(dpy)
            return True, "drag"

        return False, "unknown action"
    finally:
        x11.XCloseDisplay(dpy)


def main():
    try:
        length = int(os.environ.get("CONTENT_LENGTH", "0") or "0")
    except ValueError:
        length = 0

    if length <= 0 or length > 65536:
        _respond(False, "invalid body length")
        return

    try:
        raw = sys.stdin.buffer.read(length)
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        _respond(False, f"invalid json: {exc}")
        return

    action = str(data.get("action", ""))
    try:
        ok, msg = _inject_xtest(action, data)
        _respond(ok, msg)
    except Exception as exc:
        _respond(False, str(exc))


if __name__ == "__main__":
    main()
