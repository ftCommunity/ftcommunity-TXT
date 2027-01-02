#! /usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for managing user-installed TXT apps."""

import os
import shutil
import socket

USER_APPS_DIR = "/opt/ftc/apps/user"


def _user_app_roots():
    """Return canonical root directories where user-installed apps live."""
    roots = []
    for candidate in (USER_APPS_DIR, os.path.expanduser("~/apps")):
        real = os.path.realpath(candidate)
        if real and real not in roots:
            roots.append(real)
    return roots


def resolve_user_app_dir(app_dir):
    """Return canonical path if app_dir is a valid user app with a manifest, else None."""
    if not app_dir:
        return None
    real_app = os.path.realpath(app_dir)
    if not os.path.isdir(real_app):
        return None
    if not os.path.isfile(os.path.join(real_app, "manifest")):
        return None
    for root in _user_app_roots():
        if real_app.startswith(root + os.sep):
            return real_app
    return None


def is_user_app(app_dir):
    """Return True if app_dir points to a removable user-installed app."""
    return resolve_user_app_dir(app_dir) is not None


def notify_launcher_rescan(host="localhost", port=9000, timeout=2.0):
    """Ask the running launcher to rescan its app list."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        sock.sendall(b"rescan\n")
        return True, ""
    except OSError as exc:
        return False, str(exc)
    finally:
        sock.close()


def uninstall_app(app_dir, notify_launcher=False):
    """Remove a user-installed app directory and optionally trigger a launcher rescan.

    Returns (ok: bool, error_message: str).
    """
    real_app = resolve_user_app_dir(app_dir)
    if not real_app:
        return False, "App not found or cannot be uninstalled"

    try:
        shutil.rmtree(real_app)
    except OSError as exc:
        return False, str(exc)

    if notify_launcher:
        notify_launcher_rescan()

    return True, ""
