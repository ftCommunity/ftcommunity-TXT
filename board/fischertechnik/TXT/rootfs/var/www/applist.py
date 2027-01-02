#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#

import configparser
import html
import os
import socket
import urllib.parse

base = "/opt/ftc"


def scan_app_dirs():
    """Return a sorted list of directories containing valid app manifests."""
    app_base = os.path.join(base, "apps")
    if not os.path.isdir(app_base):
        return []
    app_groups = os.listdir(app_base)
    app_dirs = []
    for group in app_groups:
        try:
            group_path = os.path.join(app_base, group)
            if not os.path.isdir(group_path):
                continue
            for app in os.listdir(group_path):
                app_dir = os.path.join(group_path, app)
                manifestfile = os.path.join(app_dir, "manifest")
                if os.path.isfile(manifestfile):
                    manifest = configparser.RawConfigParser()
                    with open(manifestfile, "r", encoding="utf8") as fh:
                        manifest.read_file(fh)
                    appname = manifest.get("app", "name")
                    app_dirs.append((appname.lower(), appname, app_dir))
        except Exception:
            pass

    app_dirs.sort(key=lambda tup: tup[0])
    return [x[2] for x in app_dirs]


def _get_running_app():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    try:
        sock.connect(("localhost", 9000))
        sock.sendall(b"get-app\n")
        return sock.makefile().readline().strip(), True
    except socket.error:
        return "", False
    finally:
        sock.close()


def print_apptable():
    current_executable, launcher_ok = _get_running_app()

    if not launcher_ok:
        print(
            '<div class="alert-warn">Launcher is currently not responding '
            '(running app status unavailable).</div>'
        )

    print('<div class="app-grid" id="app-grid">')

    for app_dir in scan_app_dirs():
        manifestfile = os.path.join(app_dir, "manifest")
        manifest = configparser.RawConfigParser()
        try:
            with open(manifestfile, "r", encoding="utf8") as fh:
                manifest.read_file(fh)
        except Exception:
            continue

        appname = manifest.get("app", "name", fallback=os.path.basename(app_dir))
        description = manifest.get("app", "desc", fallback="")
        category = manifest.get("app", "category", fallback="")

        group_dir, app_dir_name = os.path.split(app_dir)
        group_dir_name = os.path.basename(group_dir)
        if manifest.has_option("app", "icon"):
            iconname = os.path.join(
                "apps", group_dir_name, app_dir_name, manifest.get("app", "icon")
            )
        else:
            iconname = "icon.png"

        if manifest.has_option("app", "exec"):
            exec_relative = os.path.join(
                group_dir_name, app_dir_name, manifest.get("app", "exec")
            )
        else:
            exec_relative = ""
        is_running = bool(current_executable) and (current_executable == exec_relative)

        manifest_q = urllib.parse.quote(manifestfile)
        name_esc = html.escape(appname)
        desc_esc = html.escape(description or appname)
        cat_esc = html.escape(category)
        icon_esc = html.escape(iconname)
        search_key = html.escape(f"{appname} {description} {category}".lower())
        cls = "app-card running" if is_running else "app-card"

        print(
            f'<a class="{cls}" href="appinfo.py?manifest={manifest_q}" '
            f'title="{desc_esc}" data-search="{search_key}">'
        )
        if is_running:
            print('  <span class="run-badge">Running</span>')
        print(f'  <img class="app-icon" src="{icon_esc}" alt="{name_esc}" loading="lazy" />')
        print(f'  <span class="app-name">{name_esc}</span>')
        if cat_esc:
            print(f'  <span class="app-cat">{cat_esc}</span>')
        print("</a>")

    print("</div>")


if __name__ == "__main__":
    print_apptable()
