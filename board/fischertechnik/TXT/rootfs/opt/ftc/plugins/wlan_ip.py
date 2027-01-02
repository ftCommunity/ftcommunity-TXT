#! /usr/bin/env python3
# -*- coding: utf-8 -*-

from PyQt5.QtCore import QCoreApplication

import fcntl
import socket
import struct

DEV = "wlan0"
SYS_PATH = "/sys/class/net/" + DEV + "/"
FILE_OPERSTATE = SYS_PATH + "operstate"


def name():
    return QCoreApplication.translate("PluginWlanIp", "WLAN IP")


def _get_operstate():
    try:
        with open(FILE_OPERSTATE, "r") as fh:
            return fh.read().strip()
    except OSError:
        return None


def _get_ip():
    try:
        SIOCGIFADDR = 0x8915
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            iface = struct.pack("256s", bytes(DEV[:15], "UTF-8"))
            info = fcntl.ioctl(s.fileno(), SIOCGIFADDR, iface)
            return socket.inet_ntoa(info[20:24])
    except OSError:
        return None


def icon():
    return None


def text():
    if _get_operstate() == "up":
        return _get_ip()
    return None


def status():
    # plugins/wlan.py already reports "Up, <ip>" in StatusPopup
    return None
