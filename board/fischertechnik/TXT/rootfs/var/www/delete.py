#! /usr/bin/env python3
# -*- coding: utf-8 -*-
#

import configparser
import cgi
import sys, os

if "/opt/ftc" not in sys.path:
    sys.path.insert(0, "/opt/ftc")
import app_manager

print("Content-Type: text/html")
print("")
print('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">')
print('<html xmlns="http://www.w3.org/1999/xhtml">')
print('<head><meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />')
print('<title>fischertechnik TXT community firmware</title>')
print('<link rel="stylesheet" href="txt.css" />')
print('<link rel="icon" href="/favicon.ico" type="image/x-icon" />')
print('</head><body>')
print('<h1><div class="outline"><font color="red">fischer</font><font color="#046ab4">technik</font>&nbsp;<font color="#fcce04">TXT</font></div></h1>')

print('<center>')
 
appbase = "/opt/ftc/apps"
arguments = cgi.FieldStorage()
name = arguments['app'].value

deldir = os.path.join(appbase, name)
real_app = app_manager.resolve_user_app_dir(deldir)
if real_app:
    manifest = configparser.RawConfigParser()
    with open(os.path.join(real_app, "manifest"), "r", encoding="utf8") as fh:
        manifest.read_file(fh)
    appname = manifest.get('app', 'name')

    print('<h1>Deleting "' + appname + '" app ...</h1>')
    print('Removing ' + deldir + ' and all files below<br/>')
    ok, err = app_manager.uninstall_app(real_app, notify_launcher=False)
    if not ok:
        print('<h1>Error: ' + err + '</h1>')
    else:
        print("Requesting rescan ...<br/>")
        rescan_ok, rescan_err = app_manager.notify_launcher_rescan()
        if not rescan_ok:
            print("<h1>Unable to connect to Launcher: ", rescan_err, "</h1>")
else:
    print('<h1>Error: Application not found</h1>')


print('<p/>')
print('<a href="/">Home</a>')
print('</center>')
print("</body></html>")
