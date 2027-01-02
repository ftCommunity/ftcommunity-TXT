#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Live framebuffer stream for the TXT web server.

Reads /dev/fb0 (240x320 RGB565, 153600 bytes), compresses changed frames with
zlib level 1 (~11 ms, ~10-15 KB), and streams length-prefixed binary chunks:
  [4-byte big-endian payload length][zlib-compressed RGB565 bytes]
A length of 0 is sent periodically as a keepalive so disconnects are detected
immediately and the CGI process exits cleanly with zero idle overhead.
"""

import os
import struct
import sys
import time
import urllib.parse
import zlib

FB_PATH = "/dev/fb0"
FB_WIDTH = 240
FB_HEIGHT = 320
FB_SIZE = FB_WIDTH * FB_HEIGHT * 2  # 16bpp RGB565 = 153600 bytes


def _parse_fps():
    qs = os.environ.get("QUERY_STRING", "")
    params = urllib.parse.parse_qs(qs)
    try:
        fps = float(params.get("fps", ["6"])[0])
    except ValueError:
        fps = 6.0
    return max(1.0, min(15.0, fps))


def main():
    fps = _parse_fps()
    interval = 1.0 / fps

    out = sys.stdout.buffer
    headers = (
        "Content-Type: application/octet-stream\r\n"
        "Cache-Control: no-store, no-cache, must-revalidate\r\n"
        "Pragma: no-cache\r\n"
        "X-Accel-Buffering: no\r\n"
        "\r\n"
    )
    out.write(headers.encode("ascii"))
    out.flush()

    last_raw = None
    last_send = 0.0
    keepalive_sec = 2.5

    try:
        with open(FB_PATH, "rb", buffering=0) as fb:
            while True:
                t0 = time.monotonic()
                fb.seek(0)
                raw = fb.read(FB_SIZE)
                if len(raw) != FB_SIZE:
                    time.sleep(interval)
                    continue

                if raw != last_raw:
                    payload = zlib.compress(raw, 1)
                    out.write(struct.pack(">I", len(payload)))
                    out.write(payload)
                    out.flush()
                    last_raw = raw
                    last_send = t0
                elif (t0 - last_send) >= keepalive_sec:
                    # 0-length keepalive detects closed browser connections
                    out.write(b"\x00\x00\x00\x00")
                    out.flush()
                    last_send = t0

                elapsed = time.monotonic() - t0
                sleep_for = interval - elapsed
                if sleep_for > 0.005:
                    time.sleep(sleep_for)
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass


if __name__ == "__main__":
    main()
