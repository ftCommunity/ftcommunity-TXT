#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CGI backend for the TXT Web File Explorer (/files.html).

Supports listing directories, streaming downloads/previews, chunked binary
uploads, creating folders, renaming, deleting, and viewing/editing text files.
Runs with the permissions of the lighttpd user (ftc) and zero idle overhead.
"""

import json
import mimetypes
import os
import shutil
import stat
import sys
import urllib.parse

DEFAULT_DIR = "/home/ftc"
MAX_TEXT_EDIT_BYTES = 512 * 1024  # 512 KB
CHUNK_SIZE = 65536

TEXT_EXTS = {
    ".py", ".txt", ".md", ".json", ".ini", ".cfg", ".conf", ".sh", ".html",
    ".htm", ".css", ".js", ".xml", ".yaml", ".yml", ".csv", ".log", ".ts",
    ".c", ".h", ".cpp", ".manifest", "",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
PROTECTED_DELETE_PATHS = {"/", "/home", "/home/ftc", "/opt", "/opt/ftc", "/etc", "/var", "/usr"}


def _send_json(obj, status="200 OK"):
    body = json.dumps(obj).encode("utf-8")
    sys.stdout.buffer.write(
        f"Status: {status}\r\n"
        f"Content-Type: application/json; charset=utf-8\r\n"
        f"Cache-Control: no-store\r\n"
        f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    )
    sys.stdout.buffer.write(body)
    sys.stdout.buffer.flush()


def _norm_path(raw_path):
    if not raw_path:
        return DEFAULT_DIR if os.path.isdir(DEFAULT_DIR) else "/"
    p = os.path.normpath(raw_path)
    if not p.startswith("/"):
        p = os.path.normpath(os.path.join(DEFAULT_DIR, p))
    return p


def _format_mode(mode):
    return stat.filemode(mode)


def _is_editable(name, size):
    if size > MAX_TEXT_EDIT_BYTES:
        return False
    ext = os.path.splitext(name.lower())[1]
    if ext in TEXT_EXTS:
        return True
    if name.lower() in ("manifest", "makefile", "readme", "license"):
        return True
    return False


def _is_image(name):
    return os.path.splitext(name.lower())[1] in IMAGE_EXTS


def _handle_list(params):
    path = _norm_path(params.get("path", DEFAULT_DIR))
    if not os.path.isdir(path):
        _send_json({"ok": False, "error": f"Directory not found: {path}"}, "404 Not Found")
        return

    try:
        names = os.listdir(path)
    except OSError as exc:
        _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    entries = []
    for name in names:
        full = os.path.join(path, name)
        try:
            st = os.lstat(full)
            is_link = stat.S_ISLNK(st.st_mode)
            target_st = os.stat(full) if is_link else st
            is_dir = stat.S_ISDIR(target_st.st_mode)
            size = 0 if is_dir else target_st.st_size
            mtime = int(target_st.st_mtime)
            perms = _format_mode(st.st_mode)
        except OSError:
            is_link = False
            is_dir = False
            size = 0
            mtime = 0
            perms = "??????????"

        entries.append({
            "name": name,
            "path": full,
            "is_dir": is_dir,
            "is_link": is_link,
            "size": size,
            "mtime": mtime,
            "perms": perms,
            "editable": (not is_dir) and _is_editable(name, size),
            "is_image": (not is_dir) and _is_image(name),
        })

    entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))

    parent = os.path.dirname(path) if path != "/" else None
    writable = os.access(path, os.W_OK)

    disk = None
    try:
        du = shutil.disk_usage(path)
        disk = {"total": du.total, "used": du.used, "free": du.free}
    except OSError:
        pass

    _send_json({
        "ok": True,
        "path": path,
        "parent": parent,
        "writable": writable,
        "disk": disk,
        "entries": entries,
    })


def _handle_download(params):
    path = _norm_path(params.get("path", ""))
    inline = params.get("inline", "0") == "1"
    if not os.path.isfile(path):
        _send_json({"ok": False, "error": "File not found"}, "404 Not Found")
        return

    try:
        size = os.path.getsize(path)
        fh = open(path, "rb")
    except OSError as exc:
        _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    name = os.path.basename(path)
    safe_name = name.replace('"', "_").replace("\r", "").replace("\n", "")
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    disp = "inline" if inline else "attachment"

    try:
        sys.stdout.buffer.write(
            f"Status: 200 OK\r\n"
            f"Content-Type: {ctype}\r\n"
            f"Content-Length: {size}\r\n"
            f'Content-Disposition: {disp}; filename="{safe_name}"\r\n'
            f"Cache-Control: no-store\r\n\r\n".encode("utf-8")
        )
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            sys.stdout.buffer.write(chunk)
        sys.stdout.buffer.flush()
    finally:
        fh.close()


def _handle_read(params):
    path = _norm_path(params.get("path", ""))
    if not os.path.isfile(path):
        _send_json({"ok": False, "error": "File not found"}, "404 Not Found")
        return

    try:
        size = os.path.getsize(path)
        if size > MAX_TEXT_EDIT_BYTES:
            _send_json(
                {"ok": False, "error": f"File too large to edit ({size} bytes > {MAX_TEXT_EDIT_BYTES} bytes)"},
                "413 Payload Too Large",
            )
            return
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    if b"\x00" in raw[:4096]:
        _send_json({"ok": False, "error": "Binary file cannot be opened as text"}, "415 Unsupported Media Type")
        return

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")

    _send_json({
        "ok": True,
        "path": path,
        "name": os.path.basename(path),
        "content": text,
        "size": size,
        "writable": os.access(path, os.W_OK),
    })


def _read_body_bytes():
    try:
        length = int(os.environ.get("CONTENT_LENGTH", "0") or "0")
    except ValueError:
        length = 0
    if length <= 0:
        return b""
    return sys.stdin.buffer.read(length)


def _handle_upload(params):
    dest_dir = _norm_path(params.get("path", DEFAULT_DIR))
    raw_name = params.get("name", "")
    name = os.path.basename(raw_name.replace("\\", "/")).strip()
    if not name or name in (".", ".."):
        _send_json({"ok": False, "error": "Invalid filename"}, "400 Bad Request")
        return
    if not os.path.isdir(dest_dir):
        _send_json({"ok": False, "error": "Target directory does not exist"}, "404 Not Found")
        return

    try:
        remaining = int(os.environ.get("CONTENT_LENGTH", "0") or "0")
    except ValueError:
        remaining = 0

    target = os.path.join(dest_dir, name)
    written = 0
    try:
        with open(target, "wb") as fh:
            while remaining > 0:
                chunk = sys.stdin.buffer.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    break
                fh.write(chunk)
                written += len(chunk)
                remaining -= len(chunk)
    except OSError as exc:
        _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    _send_json({"ok": True, "path": target, "name": name, "size": written})


def _handle_save(params):
    path = _norm_path(params.get("path", ""))
    if not path or path == "/":
        _send_json({"ok": False, "error": "Invalid file path"}, "400 Bad Request")
        return

    raw = _read_body_bytes()
    if len(raw) > MAX_TEXT_EDIT_BYTES * 2:
        _send_json({"ok": False, "error": "File too large"}, "413 Payload Too Large")
        return

    try:
        with open(path, "wb") as fh:
            fh.write(raw)
    except OSError as exc:
        _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    _send_json({"ok": True, "path": path, "size": len(raw)})


def _handle_json_post(action):
    try:
        body = json.loads(_read_body_bytes().decode("utf-8") or "{}")
    except Exception as exc:
        _send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, "400 Bad Request")
        return

    if action == "mkdir":
        base_dir = _norm_path(body.get("path", DEFAULT_DIR))
        name = os.path.basename(str(body.get("name", "")).strip())
        if not name or name in (".", ".."):
            _send_json({"ok": False, "error": "Invalid folder name"}, "400 Bad Request")
            return
        target = os.path.join(base_dir, name)
        try:
            os.mkdir(target)
            _send_json({"ok": True, "path": target})
        except OSError as exc:
            _send_json({"ok": False, "error": str(exc)}, "400 Bad Request")
        return

    if action == "touch":
        base_dir = _norm_path(body.get("path", DEFAULT_DIR))
        name = os.path.basename(str(body.get("name", "")).strip())
        if not name or name in (".", ".."):
            _send_json({"ok": False, "error": "Invalid file name"}, "400 Bad Request")
            return
        target = os.path.join(base_dir, name)
        if os.path.exists(target):
            _send_json({"ok": False, "error": "File already exists"}, "409 Conflict")
            return
        try:
            with open(target, "wb"):
                pass
            _send_json({"ok": True, "path": target})
        except OSError as exc:
            _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    if action == "rename":
        src = _norm_path(body.get("path", ""))
        new_name = os.path.basename(str(body.get("new_name", "")).strip())
        if not src or src in PROTECTED_DELETE_PATHS or not new_name or new_name in (".", ".."):
            _send_json({"ok": False, "error": "Invalid rename parameters"}, "400 Bad Request")
            return
        dst = os.path.join(os.path.dirname(src), new_name)
        if os.path.exists(dst):
            _send_json({"ok": False, "error": "Target already exists"}, "409 Conflict")
            return
        try:
            os.rename(src, dst)
            _send_json({"ok": True, "path": dst})
        except OSError as exc:
            _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    if action == "delete":
        target = _norm_path(body.get("path", ""))
        if not target or target in PROTECTED_DELETE_PATHS:
            _send_json({"ok": False, "error": "Protected path cannot be deleted"}, "403 Forbidden")
            return
        if not os.path.lexists(target):
            _send_json({"ok": False, "error": "Path not found"}, "404 Not Found")
            return
        try:
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target)
            else:
                os.unlink(target)
            _send_json({"ok": True})
        except OSError as exc:
            _send_json({"ok": False, "error": str(exc)}, "403 Forbidden")
        return

    _send_json({"ok": False, "error": f"Unknown action: {action}"}, "400 Bad Request")


def main():
    qs = urllib.parse.parse_qs(os.environ.get("QUERY_STRING", ""), keep_blank_values=True)
    params = {k: v[0] for k, v in qs.items() if v}
    method = os.environ.get("REQUEST_METHOD", "GET").upper()
    action = params.get("action", "list")

    if method == "GET":
        if action == "list":
            _handle_list(params)
        elif action == "download":
            _handle_download(params)
        elif action == "read":
            _handle_read(params)
        else:
            _send_json({"ok": False, "error": f"Unknown GET action: {action}"}, "400 Bad Request")
    elif method == "POST":
        if action == "upload":
            _handle_upload(params)
        elif action == "save":
            _handle_save(params)
        else:
            _handle_json_post(action)
    else:
        _send_json({"ok": False, "error": f"Unsupported method: {method}"}, "405 Method Not Allowed")


if __name__ == "__main__":
    main()
