#! /usr/bin/env python3
# -*- coding: utf-8 -*-
"""Status bar plugin that checks for firmware updates on boot and shows
a green checkmark (up to date) or yellow download arrow (update available).
"""

import configparser
import json
import os
import re
import ssl
import threading
import time
import urllib.request

from PyQt5.QtCore import QCoreApplication

VERSION_FILE = "/etc/fw-ver.txt"
CONFIG_FILE = os.path.expanduser("~/.system-update.ini")
STATUS_CACHE = "/tmp/fw_update_status.json"
DEFAULT_SOURCE = "ftCommunity/ftcommunity-TXT"
USER_AGENT = "ftcommunity-TXT-updater/1.2"

# 16x16 XPM: white circular sync arrows with green checkmark inside (up to date)
ICON_UP_TO_DATE = [
    "16 16 3 1 ",
    "  c None",
    "w c #ffffff",
    "g c #51cf66",
    "    wwwwwww     ",
    "  ww       ww w ",
    " w          www ",
    " w         wwww ",
    "w               ",
    "w          gg   ",
    "          gg    ",
    "   gg    gg     ",
    "    gg  gg      ",
    "     gggg       ",
    "      gg       w",
    "               w",
    "wwww          w ",
    "www          w  ",
    "w ww       ww   ",
    "     wwwwwww    ",
]

# 16x16 XPM: white circular sync arrows with yellow down arrow inside (update available)
ICON_UPDATE_AVAILABLE = [
    "16 16 3 1 ",
    "  c None",
    "w c #ffffff",
    "y c #fcce04",
    "    wwwwwww     ",
    "  ww       ww w ",
    " w          www ",
    " w         wwww ",
    "w      yy       ",
    "w      yy       ",
    "       yy       ",
    "    yyyyyyyy    ",
    "     yyyyyy     ",
    "      yyyy      ",
    "       yy      w",
    "               w",
    "wwww          w ",
    "www          w  ",
    "w ww       ww   ",
    "     wwwwwww    ",
]

_state = {
    "status": None,   # None | "up_to_date" | "update_available"
    "current": "",
    "latest": "",
    "mtime": 0.0,
}
_worker_started = False


def _read_current_version():
    try:
        return open(VERSION_FILE, "r", encoding="utf-8").read().strip()
    except OSError:
        return ""


def _read_source():
    cfg = configparser.RawConfigParser()
    try:
        if os.path.isfile(CONFIG_FILE):
            cfg.read(CONFIG_FILE, encoding="utf-8")
            val = cfg.get("update", "source", fallback="").strip()
            if val:
                return val
    except Exception:
        pass
    return DEFAULT_SOURCE


def _parse_repo_slug(source):
    s = (source or "").strip().rstrip("/")
    m = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", s)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", s):
        return s
    return DEFAULT_SOURCE


def _ver_tuple(v):
    nums = [int(x) for x in re.findall(r"\d+", str(v or ""))[:4]]
    while len(nums) < 3:
        nums.append(0)
    is_pre = bool(re.search(r"[a-zA-Z]", str(v or "").lstrip("vV")))
    return (tuple(nums), 0 if is_pre else 1)


def _has_network():
    for dev in ("wlan0", "eth0", "usb0"):
        try:
            if open(f"/sys/class/net/{dev}/operstate", "r").read().strip() == "up":
                return True
        except OSError:
            pass
    return False


def _save_cache(status, current, latest):
    payload = {
        "status": status,
        "current": current,
        "latest": latest,
    }
    try:
        with open(STATUS_CACHE, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except OSError:
        pass


def _load_cache_if_newer():
    try:
        st = os.stat(STATUS_CACHE)
        if st.st_mtime > _state["mtime"]:
            with open(STATUS_CACHE, "r", encoding="utf-8") as f:
                data = json.load(f)
            _state["status"] = data.get("status")
            _state["current"] = str(data.get("current") or "")
            _state["latest"] = str(data.get("latest") or "")
            _state["mtime"] = st.st_mtime
    except Exception:
        pass


def _check_once():
    current = _read_current_version()
    if not current:
        return False
    slug = _parse_repo_slug(_read_source())
    url = f"https://api.github.com/repos/{slug}/releases?per_page=10"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            releases = json.loads(resp.read(256 * 1024).decode("utf-8", errors="replace"))
    except Exception:
        return False

    if not isinstance(releases, list):
        return False

    best_ver = None
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "").strip().lstrip("vV")
        if not tag:
            continue
        if best_ver is None or _ver_tuple(tag) > _ver_tuple(best_ver):
            best_ver = tag

    if best_ver is None:
        status = "up_to_date"
        latest = current
    elif _ver_tuple(best_ver) > _ver_tuple(current):
        status = "update_available"
        latest = best_ver
    else:
        status = "up_to_date"
        latest = best_ver

    _state["status"] = status
    _state["current"] = current
    _state["latest"] = latest
    _save_cache(status, current, latest)
    return True


def _bg_worker():
    # Wait briefly after boot until network is up (up to ~2 minutes)
    time.sleep(4.0)
    for _ in range(24):
        if _has_network():
            if _check_once():
                return
            time.sleep(10.0)
        else:
            time.sleep(5.0)


def _ensure_started():
    global _worker_started
    if not _worker_started:
        _worker_started = True
        _load_cache_if_newer()
        if _state["status"] is None:
            threading.Thread(target=_bg_worker, daemon=True).start()


def name():
    return QCoreApplication.translate("PluginUpdate", "Update")


def icon():
    _ensure_started()
    _load_cache_if_newer()
    if _state["status"] == "update_available":
        return ICON_UPDATE_AVAILABLE
    if _state["status"] == "up_to_date":
        return ICON_UP_TO_DATE
    return None


def status():
    _ensure_started()
    _load_cache_if_newer()
    if _state["status"] == "update_available":
        return f"{_state['latest']} available"
    if _state["status"] == "up_to_date":
        return f"Up to date ({_state['current']})"
    return None
