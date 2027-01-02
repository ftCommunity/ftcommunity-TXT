#! /usr/bin/env python3
# -*- coding: utf-8 -*-

# launcher.py
# TouchUI launcher application.
# (c) 2016-2017 by Till Harbaum

import configparser, datetime
import sys, os, shutil, subprocess
import select, time, locale
import platform
import xml.etree.ElementTree as ET

from TouchStyle import TouchDialog, TouchApplication, TouchMessageBox, \
    BUTTON_THREAD, getScreenSize, BusyAnimation

from PyQt5.QtCore import *
from PyQt5.QtGui import *
from PyQt5.QtWidgets import *
from PyQt5.QtNetwork import *

LOGFILE = "/tmp/launcher.log"
if __name__ == "__main__":
    # Expose __main__ as "launcher" so plugins importing LauncherPlugin reuse
    # this module instead of importing launcher.py a second time.
    sys.modules.setdefault("launcher", sys.modules[__name__])
    from logger import init_logger
    init_logger(LOGFILE)

PLUGINS_DIR = "plugins"

# PTYs are not available on windows.
if platform.system() != 'Windows':
    import pty

THEME = "default"

CTRL_PORT = 9000


# make sure all file access happens relative to this script
BASE = os.path.dirname(os.path.realpath(__file__))

        
class PlainDialog(QDialog):
    """A simple dialog without any decorations (and this without
    the user being able to get rid of it by himself)
    """
    def __init__(self):
        super(PlainDialog, self).__init__()
        self.setFixedSize(getScreenSize())
        self.setObjectName("centralwidget")

    def exec_(self):
        QDialog.showFullScreen(self)
        QDialog.exec_(self)


class MessageDialog(PlainDialog):
    """A fullscreen message dialog. Currently only used to show the
    "shutting down" message
    """
    def __init__(self, str):
        super(MessageDialog, self).__init__()
        self.layout = QVBoxLayout()
        self.layout.addStretch()
        lbl = QLabel(str)
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignCenter)
        self.layout.addWidget(lbl)
        self.layout.addStretch()
        self.setLayout(self.layout)


class ConfirmationDialog(PlainDialog):
    """A fullscreen confirmation dialog.

    This can be called by an external application via the built-in tcp server
    to e.g. get some user feedback.
    """
    def __init__(self, sock, str):
        super(ConfirmationDialog, self).__init__()
        self.sock = sock
        strings = str.split("\\n")
        self.layout = QVBoxLayout()
        self.layout.addStretch()
        # display the message itself
        for s in strings:
            # a small label
            if s.startswith("\\s"):
                lbl = QLabel(s[2:])
                lbl.setObjectName("smalllabel")
            elif s.startswith("\\t"):
                lbl = QLabel(s[2:])
                lbl.setObjectName("tinylabel")
            else:
                lbl = QLabel(s)
            lbl.setWordWrap(True)
            lbl.setAlignment(Qt.AlignCenter)
            self.layout.addWidget(lbl)
            self.layout.addStretch()
        # display a the "ok" + "cancel" buttons
        button_box = QWidget()
        button_layout = QHBoxLayout()
        button_box.setLayout(button_layout)
        button_layout.addStretch()
        self.ok_but = QPushButton(QCoreApplication.translate("Dialog", "Ok"))
        self.ok_but.clicked.connect(self.on_button_clicked)
        button_layout.addWidget(self.ok_but)
        button_layout.addStretch()
        self.cancel_but = QPushButton(QCoreApplication.translate("Dialog", "Cancel"))
        self.cancel_but.clicked.connect(self.on_button_clicked)
        button_layout.addWidget(self.cancel_but)
        button_layout.addStretch()
        self.layout.addWidget(button_box)
        self.layout.addStretch()
        self.setLayout(self.layout)        

    def on_button_clicked(self):
        # disable buttons so user doesn't click them again
        # before the dialog is close by the timer
        self.ok_but.setDisabled(True)
        self.cancel_but.setDisabled(True)
        # send button label back to tcp client
        self.sock.write((self.sender().text() + "\n").encode("utf8"))
        # close dialog after 1 second
        close_timer = QTimer(self)
        close_timer.setSingleShot(True)
        close_timer.timeout.connect(self.on_close_timer)
        close_timer.start(1000)
        self.sock.close()    # close tcp connection

    def on_close_timer(self):
        self.close()         # close dialog


class StatusPopup(QFrame):
    """Status bar at the screens top
    """
    def __init__(self, plugins, bar, parent=None):
        super(StatusPopup, self).__init__(parent=parent)
        self.setObjectName("statuspopup")
        self.setVisible(True)
        self.setAutoFillBackground(True)
        self.setWindowFlags(Qt.Popup)
        # open popup centered on top of parent
        self.move(parent.mapToGlobal(QPoint(0, bar.height())))
        self.messages = [QLocale().toString(QDate.currentDate())]
        # get status messages from widgets
        for name in sorted(plugins):
            status = plugins[name].status()
            if status: self.messages.append(plugins[name].name() + ": " + status)
        self.setMinimumSize(parent.width(), bar.height())
        self.setMaximumSize(parent.width(), parent.height())
        vbox = QVBoxLayout()
        line = None
        for i in self.messages:
            label = QLabel(i)
            label.setObjectName("statuslabel")
            vbox.addWidget(label)
            if not line:
                line = QFrame()
                line.setFrameShape(QFrame.HLine)
                line.setObjectName("statusframe")
                vbox.addWidget(line)
        self.setLayout(vbox)
        self.adjustSize()


class StatusBar(QWidget):
    def __init__(self, parent=None):
        super(StatusBar, self).__init__(parent=parent)
        self.setObjectName("statusbar")
        self.setVisible(True)
        self.setAutoFillBackground(True)
        # scan for plugins
        self.plugins = {}
        for file in os.listdir(os.path.join(BASE, PLUGINS_DIR)):
            if file.endswith(".py"):
                fname = os.path.splitext(os.path.basename(file))[0]
                self.plugins[fname] = __import__(PLUGINS_DIR + "." + fname,
                                            globals(), locals(), ['object'])
        self._pixmap_cache = {}
        self._last_snapshot = None
        self._cached_time = ""
        self._cached_pixmaps = []
        self._refresh_state(repaint=False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._refresh_state)
        self.timer.start(3000) # check plugins/clock periodically; repaint only on change

    def _refresh_state(self, repaint=True):
        time_str = QLocale().toString(QTime.currentTime(), QLocale.ShortFormat)
        raw_icons = []
        for name in sorted(self.plugins):
            data = self.plugins[name].icon()
            raw_icons.append(tuple(data) if data else None)
        snapshot = (time_str, tuple(raw_icons))
        if snapshot == self._last_snapshot:
            return
        self._last_snapshot = snapshot
        self._cached_time = time_str
        pixmaps = []
        for key in raw_icons:
            if key is not None:
                pix = self._pixmap_cache.get(key)
                if pix is None:
                    pix = QPixmap(list(key))
                    self._pixmap_cache[key] = pix
                if not pix.isNull():
                    pixmaps.append(pix)
        self._cached_pixmaps = pixmaps
        if repaint:
            super(StatusBar, self).update()

    def mousePressEvent(self, event):
        popup = StatusPopup(self.plugins, self, self.parent())
        popup.show()

    # the whole status bar uses custom painting
    def paintEvent(self, event):
        painter = QPainter()
        painter.begin(self)
        # Explictely draw background. Rasp-Pi needs that ...
        painter.fillRect(self.rect(), self.palette().color(self.backgroundRole()))
        # draw the time at the very right
        painter.drawText(QRect(QPoint(0, 0), self.size()),
              Qt.AlignRight, self._cached_time)
        # draw all cached plugin icons from the left
        x = 0
        for icon in self._cached_pixmaps:
            painter.drawPixmap(x, 0, icon)
            x += icon.width()
        painter.end()

    def update(self):
        self._refresh_state(repaint=True)


class TouchTopWidget(QWidget):
    """The TXT/RPi does not use windows. Instead we just paint custom
    toplevel windows fullscreen
    """
    power_button_pressed = pyqtSignal()

    def __init__(self, parent=None):
        super(TouchTopWidget, self).__init__(parent)
        # the setFixedSize is only needed for testing on a desktop pc
        # the centralwidget name makes sure the themes background
        # gradient is being used
        self.setFixedSize(getScreenSize())
        self.setObjectName("centralwidget")
        # create a vertical layout for the statusbar
        self.top_layout = QVBoxLayout()
        self.top_layout.setSpacing(0)
        self.top_layout.setContentsMargins(0, 0, 0, 0)
        self.statusbar = StatusBar(self)
        self.top_layout.addWidget(self.statusbar)
        # create a vertical layout for the main user interface
        self.main_widget = QWidget()
        self.layout = QVBoxLayout()
        self.layout.setSpacing(0)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.main_widget.setLayout(self.layout)
        self.top_layout.addWidget(self.main_widget)
        self.setLayout(self.top_layout)
        # on arm (TXT), connect to the power button monitor thread
        if BUTTON_THREAD:
            BUTTON_THREAD.power_button_released.connect(self.on_power_button)

    def on_power_button(self):
        # only react if no app is currently running
        if self.main_widget.isActiveWindow():
            # try to get up one folder level
            self.power_button_pressed.emit()

    def addWidget(self, w):
        self.layout.addWidget(w)

    # TXT windows are always fullscreen
    def show(self):
        # go fullscreen on small displays, stay windowed otherwise
        s = getScreenSize() 
        if s.height() < 480 or s.width() < 480: 
            QWidget.showFullScreen(self)
        else:
            QWidget.show(self)


class Icon(QPixmap):
    def __init__(self, name, parent=None):
        super(Icon, self).__init__(os.path.join(BASE, "media", name), parent)


# let the user enter the name of a new folder
def FolderName(parent=None):
    """Lazily import TouchKeyboard only when creating a new folder."""
    from touch_keyboard import TouchKeyboard
    return TouchKeyboard(parent)


class FolderOpIcon(QToolButton):
    def __init__(self, type, parent=None):
        super(FolderOpIcon, self).__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        pix = Icon(type + ".png")
        icon = QIcon(pix)
        self.setIcon(icon)
        self.setIconSize(pix.size())


class UninstallOpIcon(QToolButton):
    """Red trash-can icon button for uninstalling user apps from AppPopup."""
    def __init__(self, parent=None):
        super(UninstallOpIcon, self).__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        pix = QPixmap(48, 48)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        # Red circle badge
        p.setPen(QPen(QColor("#ffffff"), 2.0))
        p.setBrush(QColor("#c92a2a"))
        p.drawEllipse(QRectF(3, 3, 42, 42))
        # White trash-can glyph
        pen = QPen(QColor("#ffffff"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        # Lid + handle
        p.drawLine(QPointF(15, 16), QPointF(33, 16))
        p.drawRect(QRectF(21, 12, 6, 4))
        # Bin body
        p.drawRoundedRect(QRectF(17, 17, 14, 18), 2, 2)
        # Vertical slats
        p.drawLine(QPointF(21, 21), QPointF(21, 31))
        p.drawLine(QPointF(27, 21), QPointF(27, 31))
        p.end()
        self.setIcon(QIcon(pix))
        self.setIconSize(pix.size())

# ========================== the central list of objects ===========================

class BaseItem(dict):
    def __init__(self, name):
        dict.__init__(self)
        self["name"] = name


class AppItem(BaseItem):
    def __init__(self, name):
        super(AppItem, self).__init__(name)

    def local_path(self):
        app_group, app_dir_name = os.path.split(self['dir'])
        return os.path.join(os.path.basename(app_group), app_dir_name)


class FolderItem(BaseItem):
    def __init__(self, name):
        super(FolderItem, self).__init__(name)
        self["apps"] = AppList(self)  # start with an empty app list
        self["icon"] = Icon("icon_folder.png")

    def updateIcon(self):
        self["apps"].sort()
        # start with a fresh icon
        self["icon"] = QPixmap(os.path.join(BASE, "media", "icon_folder.png"))
        # and create a folder icon of the first content icon
        painter = QPainter(self["icon"])
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        # positions and size of sub icons
        folder_grid = {'x': 3, 'y': 2}
        offset = {'x': 1, 'y': 16}
        border = 2
        spacing = 2
        iw = int((64 - 2 * border - (folder_grid['x'] - 1) * spacing) / folder_grid['x'])
        ih = int((64 - 2 * border - (folder_grid['y'] - 1) * spacing) / folder_grid['y'])
        if ih > iw:
            ih = iw
        if ih < iw:
            iw = ih
        sub_icons = 0
        for app in self["apps"]:
            # ignore all folders
            if "exec" in app and sub_icons < (folder_grid['x'] * folder_grid['y']):
                pos_x = offset['x'] + border + (iw + spacing) * int(sub_icons % folder_grid['x'])
                pos_y = offset['y'] + border + (ih + spacing) * int(sub_icons / folder_grid['x'])
                # add small versions of the app icon onto this
                painter.drawPixmap(QRect(pos_x, pos_y, iw, ih), app["icon"])
                sub_icons += 1
 

class FolderUpItem(FolderItem):

    def __init__(self, name, apps):
        super(FolderUpItem, self).__init__(name)
        self["up_folder"] = True   # to ignore this when searching through the app tree
        self["apps"] = apps
        self["icon"] = Icon("icon_folder_up.png")


class AppList(list):
    """An app list contains a list of icons an folders and methods to work on them
    """
    def __init__(self, parent_folder=None):
        super(AppList, self).__init__()
        self.parent_folder = parent_folder

    def dump(self):
        for a in self:
            if "exec" in a:
                print(" " + a["name"])
            elif "up_folder" in a:
                print("<" + a["name"])
            else:
                print("+" + a["name"])

    def sort(self):
        """sort the current list"""
        # return a sorted list
        # This is actually rather tricky. Locale is being set after locading
        # the locale file
        list.sort(self, key=self.key_name_sort)

    @staticmethod
    def key_name_sort(value):
        # folders are always "in front" of apps and the "up" folder is
        # always first
        if "exec" in value:
            c = "E"
        elif not "up_folder" in value:
            c = "D"
        else:
            c = "C"
        return c + locale.strxfrm(value["name"])

    def append(self, item):
        # if it's a subfolder that's being appended, then add an appropriate
        # "up" entry to it and create the appropriate icon
        if isinstance(item, FolderItem):
            up_folder = FolderUpItem(item["name"], self)
            if "category" in item:
                up_folder["category"] = item["category"]
            item["apps"].insert(0, up_folder)
            # give FolderItem a reference to this list to allow is to move
            # up the hierarchy
            item["parent"] = self
            item.updateIcon()
        list.append(self, item)

    def getRoot(self):
        # check if there's a "up_folder" in this list
        # and return the root of that
        if "up_folder" in self[0]:
            return self[0]["apps"].getRoot()
        # otherwise this is the root
        return self

    def getPath(self):
        # assemble current path
        if "up_folder" in self[0]:
            if "category" in self[0]:
                name = "~" + self[0]["category"]
            else:
                # escape reserved characters
                name = self[0]["name"].replace("&", "&amp;") \
                                      .replace("~", "&tilda;") \
                                      .replace("/", "&slash;")
            path = self[0]["apps"].getPath() + "/" + name
        else:
            path = ""
        return path

    @staticmethod
    def filename():
        return os.path.join(os.path.expanduser("~"), ".launcher.xml")
    
    # export this whole list into an xml file
    def export(self):
        root = ET.Element("launcher")
        self.export_list(ET.SubElement(root, "apps"), True, self)
        ET.ElementTree(root).write(self.filename())    

    def export_list(self, parent, is_root, apps):
        for a in apps:
            if "exec" in a:
                # ignore apps on root level. This where they end up, anyway
                if not is_root:
                    ET.SubElement(parent, "app", path=a.local_path())
            elif not "up_folder" in a:
                folder = ET.SubElement(parent, "folder", name=a["name"])
                if "category" in a:
                    folder.set("category", a["category"])
                self.export_list(folder, False, a["apps"])

    def parse_tree(self, apps, elem, category_map):
        for child in elem:
            if child.tag == "folder" and "name" in child.attrib:
                # Translate folder names if they match a category
                folder = FolderItem(child.attrib["name"])
                if "category" in child.attrib:
                    if child.attrib["category"] in category_map:
                        folder["name"] = category_map[child.attrib["category"]]
                        folder["category"] = child.attrib["category"]
                
                apps.append(folder)
                self.parse_tree(folder["apps"], child, category_map)
                folder.updateIcon()
            if child.tag == "app" and "path" in child.attrib:
                # try to find app in self
                for c in self:
                    if "exec" in c and c.local_path() == child.attrib["path"]:
                        apps.append(c)  # add app to folders app list
                        self.remove(c)  # remove app from root app list
                
    def apply_tree(self, category_map):
        # try to load file, just bail out if anything goes wrong
        try:
            tree = ET.parse(self.filename())
        except:
            return False
            
        root = tree.getroot()
        if root.tag == "launcher":
            for child in root:
                if child.tag == "apps":
                    self.parse_tree(self, child, category_map)
        
        return True

    def getFolderList(self, folders):
        if len(folders) == 0:
            return self

        for a in self:
            if not "exec" in a:
                if folders[0].startswith("~"):
                    # search by category if that was given
                    if "category" in a:
                        if a["category"] == folders[0][1:]:
                            return a["apps"].getFolderList(folders[1:])
                else:
                    folder = folders[0]
                    folder = folder.replace("&slash;", "/")
                    folder = folder.replace("&tilda;", "~")
                    folder = folder.replace("&amp;", "&")

                    # otherwise search by name
                    if a["name"] == folder:
                        return a["apps"].getFolderList(folders[1:])
            

class FolderList(TouchDialog):
    """Folder selection dialog.
    """
    selected = pyqtSignal(object)

    class FolderListWidget(QListWidget):
        selected = pyqtSignal(object)

        def __init__(self, apps, parent=None):
            QListWidget.__init__(self, parent)
            self.setUniformItemSizes(True)
            self.setViewMode(QListView.ListMode)
            self.setMovement(QListView.Static)
            self.setIconSize(QSize(32, 32))
            #self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
            #QScroller.grabGesture(self.viewport(), QScroller.LeftMouseButtonGesture);

            # add all folders
            for a in apps:
                if not "exec" in a and not "up_folder" in a:
                    item = QListWidgetItem(QIcon(a["icon"]), a["name"])
                    item.setData(Qt.UserRole, a)
                    self.addItem(item)

            # react on clicks
            self.itemClicked.connect(self.onItemClicked)

        def onItemClicked(self, item):
            self.selected.emit(item.data(Qt.UserRole))

    def __init__(self, apps, parent=None):
        super(FolderList, self).__init__(QCoreApplication.translate("Folder", "Select"), parent)
        self.list = self.FolderListWidget(apps, self)
        self.list.selected.connect(self.on_selected)
        self.setCentralWidget(self.list)

    def on_selected(self, folder):
        self.close()
        self.selected.emit(folder)


class AppPopup(QFrame):
    refresh = pyqtSignal()
    go_to_folder = pyqtSignal(object)

    HEIGHT = 124
    
    def __init__(self, parent=None):
        super(AppPopup, self).__init__(parent)
        self.setWindowFlags(Qt.Popup)
        self.setObjectName("popup")
        # remove bottom/right/left borders
        self.setStyleSheet("QFrame { border-bottom: 0; border-left: 0; border-right: 0; }")

        # set size
        screenSize = getScreenSize()
        self.resize(screenSize.width(), self.HEIGHT)
        
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)
        title = QLabel(self.parent().app["name"], self)
        title.setObjectName("titlebar")
        title.setAlignment(Qt.AlignCenter)
        title.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        vbox.addWidget(title)
        self.setLayout(vbox)
        # get access to the icongrid
        icongrid = self.parent().parent()
        # add three icons
        hbox_w = QWidget(self)
        hbox = QHBoxLayout()
        has_up_folder = False
        sub_folders = 0
        for a in icongrid.apps:
            if "up_folder" in a:
                has_up_folder = True
            elif not "dir" in a:
                sub_folders += 1
        # remove only works if the current folder is not the top folder ...
        if has_up_folder:
            if len(icongrid.apps) > 2:
                # ... and if there will be at least one app icon (plust the dir-up) left
                remove = FolderOpIcon("icon_remove_from_folder", self)
                remove.clicked.connect(self.on_remove)
                hbox.addWidget(remove)
            else:
                # otherwise remove the entire folder 
                remove_and_delete = FolderOpIcon("icon_remove_from_folder_and_delete_folder", self)
                remove_and_delete.clicked.connect(self.on_remove_and_delete)
                hbox.addWidget(remove_and_delete)
        # can only move into existing folder if there is at least one
        if sub_folders > 0:
            move = FolderOpIcon("icon_move_into_folder", self)
            move.clicked.connect(self.on_move)
            hbox.addWidget(move)
        move_new = FolderOpIcon("icon_move_into_new_folder", self)
        move_new.clicked.connect(self.on_move_new)
        hbox.addWidget(move_new)
        if self._user_app_path() is not None:
            uninstall = UninstallOpIcon(self)
            uninstall.clicked.connect(self.on_uninstall)
            hbox.addWidget(uninstall)
        hbox_w.setLayout(hbox)
        vbox.addWidget(hbox_w)
        vbox.addStretch()
        self.setLayout(vbox)
        
        # open popup at the roots bottom
        self.move(QPoint(0, screenSize.height() - self.height()))

    def _user_app_path(self):
        app = self.parent().app
        app_dir = app.get("dir")
        if not app_dir:
            return None
        real_app = os.path.realpath(app_dir)
        real_user_root = os.path.realpath(os.path.expanduser("~/apps"))
        if real_app.startswith(real_user_root + os.sep) and os.path.isdir(real_app):
            return real_app
        return None

    def on_uninstall(self):
        appicon = self.parent()
        icongrid = appicon.parent()
        app_name = appicon.app.get("name", "")
        real_app = self._user_app_path()
        self.close()
        if not real_app:
            return

        msg = TouchMessageBox(QCoreApplication.translate("Uninstall", "Uninstall"), icongrid)
        msg.setText(QCoreApplication.translate("Uninstall", "Uninstall '%s'?") % app_name)
        msg.setPosButton(QCoreApplication.translate("Uninstall", "Yes"))
        msg.setNegButton(QCoreApplication.translate("Uninstall", "No"))
        res = msg.exec_()
        if not res[0] or res[1] != QCoreApplication.translate("Uninstall", "Yes"):
            return

        try:
            shutil.rmtree(real_app)
        except Exception as exc:
            err = TouchMessageBox(QCoreApplication.translate("Uninstall", "Error"), icongrid)
            err.setText(str(exc))
            err.setPosButton("OK")
            err.exec_()
            return

        # Remove app from current folder list and clean up now-empty subfolder if needed
        if appicon.app in icongrid.apps:
            icongrid.apps.remove(appicon.app)
        if icongrid.apps.parent_folder:
            if len(icongrid.apps) <= 1 and "parent" in icongrid.apps.parent_folder:
                parent_apps = icongrid.apps.parent_folder["parent"]
                if icongrid.apps.parent_folder in parent_apps:
                    parent_apps.remove(icongrid.apps.parent_folder)
                self.go_to_folder.emit(parent_apps)
            else:
                icongrid.apps.parent_folder.updateIcon()
        self.refresh.emit()

    def app_move_one_folder_up(self):
        # parent is the appicon, parent.parent is the icongrid
        appicon = self.parent()
        icongrid = self.parent().parent()
        # remove from current app list
        if not icongrid.apps.parent_folder or not "parent" in icongrid.apps.parent_folder:
            return False
        # get the parent list
        # (it's the parent list referenced in the parent folder)
        parent_list = icongrid.apps.parent_folder["parent"]
        parent_list.append(appicon.app)
        # update grandparents folder icon if it exists
        if icongrid.apps.parent_folder["parent"].parent_folder:
            icongrid.apps.parent_folder["parent"].parent_folder.updateIcon()
        # and remove it from current list
        icongrid.apps.remove(appicon.app)
        # update parent icon
        icongrid.apps.parent_folder.updateIcon()
        return True
            
    def on_remove(self):
        self.close()
        self.app_move_one_folder_up()
        self.refresh.emit()

    def on_remove_and_delete(self):
        self.close()
        if self.app_move_one_folder_up():
            icongrid = self.parent().parent()
            if icongrid.apps.parent_folder and "parent" in icongrid.apps.parent_folder:
                # remove the now empty folder
                parent_apps = icongrid.apps.parent_folder["parent"]
                parent_apps.remove(icongrid.apps.parent_folder)
                # go up one folder
                self.go_to_folder.emit(parent_apps)
            self.refresh.emit()
        
    def on_move(self):
        self.close()
        icongrid = self.parent().parent()
        folder_list = FolderList(icongrid.apps, self)
        folder_list.selected.connect(self.on_move_to_folder)
        folder_list.show()
        folder_list.exec_()

    def move_to_folder(self, folder):
        # parent is the appicon, parent.parent is the icongrid
        appicon = self.parent()
        icongrid = self.parent().parent()
        # add app to new folder
        folder["apps"].append(appicon.app)
        # remove app from current folder
        icongrid.apps.remove(appicon.app)
        # generate icon for new folder
        folder.updateIcon()
        # and finally sort current list so the new icon
        # shows up in the right place
        icongrid.apps.sort()
        # the parent folder icon also may have to be redone
        if icongrid.apps.parent_folder:
            icongrid.apps.parent_folder.updateIcon()

    def on_move_to_folder(self, folder):
        self.move_to_folder(folder)
        self.refresh.emit()
        
    def on_move_new(self):
        self.close()
        # request name of new folder from user
        folder_name = FolderName(self)
        folder_name.show()
        folder_name.exec_()
        text = folder_name.text()
        if text:
            self.on_new_folder(text)
            

    def on_new_folder(self, name):
        icongrid = self.parent().parent()
        # create a new folder in the current list
        folder = FolderItem(name)
        # and append it to the parent dir
        icongrid.apps.append(folder)
        self.move_to_folder(folder)
        # request refresh of current view since there's
        # now a new folder
        self.refresh.emit()


class AppIcon(QToolButton):
    refresh = pyqtSignal()
    go_to_folder = pyqtSignal(object)

    # horizontal room the button needs around the text so that the whole
    # button stays inside its grid column
    TEXT_MARGIN = 8

    def __init__(self, app, column_width=80, parent=None):
        super(AppIcon, self).__init__(parent)
        self.app = app
        # names are elided to the button width (see resizeEvent); the
        # maximum width keeps the button and the icon grid inside the screen
        self._full_name = app["name"]
        self.setText(self._full_name.replace("&", "&&"))
        self.setToolTip(self._full_name)
        self.setIcon(QIcon(app["icon"]))
        self.setIconSize(app["icon"].size())
        self.setMaximumWidth(column_width)
        self.grabGesture(Qt.TapAndHoldGesture, Qt.DontStartGestureOnChildren)

        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setObjectName("launcher-icon")

        # set when the tap-and-hold gesture has opened the popup, so the
        # mouse release ending the long press must not launch the app
        self._longpress = False

    def resizeEvent(self, event):
        # elide the name to the available width. At this point the widget
        # has its final font, including the stylesheet settings.
        fm = QFontMetrics(self.font())
        text = fm.elidedText(self._full_name, Qt.ElideRight,
                             max(0, self.width() - self.TEXT_MARGIN))
        text = text.replace("&", "&&")
        if text != self.text():
            QToolButton.setText(self, text)
        QToolButton.resizeEvent(self, event)

    def event(self, event):
        if event.type() != QEvent.Gesture:
            return QToolButton.event(self, event)

        for g in event.activeGestures():
            if g.state() == Qt.GestureFinished:
                self._longpress = True
                self.setDown(False)
                # get all the app details from the IconGrid
                popup = AppPopup(self)
                popup.refresh.connect(self.on_refresh)
                popup.go_to_folder.connect(self.on_go_to_folder)
                popup.show()

        event.accept()
        return True

    def mousePressEvent(self, event):
        # a fresh press always starts a normal click cycle; this also
        # clears a stale flag when the popup grabbed the release
        self._longpress = False
        QToolButton.mousePressEvent(self, event)

    def mouseReleaseEvent(self, event):
        if self._longpress:
            # the release ends a long press; do not emit clicked
            self._longpress = False
            event.accept()
            return
        QToolButton.mouseReleaseEvent(self, event)

        
    def on_refresh(self):
        self.refresh.emit()

    def on_go_to_folder(self, apps):
        self.go_to_folder.emit(apps)


class IconGrid(QWidget):
    """The main icon grid
    """
    launch = pyqtSignal(str)
    open_folder = pyqtSignal(AppList)

    def __init__(self, apps):
        super(IconGrid, self).__init__()
        self.apps = apps
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
        self.grid = QGridLayout()
        self.grid.setSpacing(0)
        self.grid.setContentsMargins(0, 10, 0, 10)
        self.setLayout(self.grid)

        self.columnWidth = 80
        # event to know the final size when creating the icon grid
        self.columns = getScreenSize().width() // self.columnWidth
        self.button_app = None
        self._page_cache = {}

        self.createAppIcons()
        for i in range(self.columns):
            self.grid.setColumnMinimumWidth(i, self.columnWidth)

    def _detach_grid_widgets(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()

    def clearCache(self):
        """Destroy cached AppIcon widgets across all folders."""
        self._detach_grid_widgets()
        for _apps_ref, buttons in self._page_cache.values():
            for btn in buttons:
                btn.deleteLater()
        self._page_cache.clear()

    def setButtonApp(self, app):
        self.button_app = app

    def getPath(self):
        # remove any trailing "/"
        return self.apps.getPath().lstrip("/")

    def setPath(self, path):
        # empty path given? Return root
        if not path:
            self.setApps(self.apps.getRoot())
            return
        # otherwise try to set path
        self.setApps(self.apps.getRoot().getFolderList(path.split("/")))

    def createAppIcons(self):
        self._detach_grid_widgets()

        cache_key = id(self.apps)
        cached = self._page_cache.get(cache_key)
        if cached is not None and cached[0] is self.apps:
            # re-use self._page_cache
            buttons = cached[1]
        else:
            # build up buttons and self._page_cache
            buttons = []
            for app in self.apps:
                but = AppIcon(app, self.columnWidth, self)
                but.refresh.connect(self.on_refresh)
                but.go_to_folder.connect(self.on_go_to_folder)
                if "exec" in app:
                    but.clicked.connect(self.do_launch)
                else:
                    but.clicked.connect(self.do_open_folder)
                buttons.append(but)
            self._page_cache[cache_key] = (self.apps, buttons)

        for index, but in enumerate(buttons):
            self.grid.addWidget(but, index // self.columns, index % self.columns, Qt.AlignCenter)
            but.show()

    def on_refresh(self):
        # the item tree has changed
        # write updated tree to disk
        self.apps.getRoot().export()
        # rebuild cached icons to reflect folder changes
        self.clearCache()
        self.createAppIcons()

    def on_go_to_folder(self, apps):
        self.setApps(apps)

    def on_power_button(self):
        # check if we are in a sub folder
        if "up_folder" in self.apps[0]:
            self.setApps(self.apps[0]["apps"])
        elif self.button_app:
            print("Launch", self.button_app)
            self.launch.emit(self.button_app)

    def setApps(self, apps):
        if not apps:
            return
        self.apps = apps
        if self.columns > 0:
            self.createAppIcons()

    def do_launch(self, clicked):
        # get the executable name relative to the app dir
        if not "dir" in self.sender().app:
            return
        executable = os.path.join(self.sender().app.local_path(), self.sender().app['exec'])
        self.launch.emit(executable)

    def do_open_folder(self, clicked):
        name = self.sender().app["name"]
        for app in self.apps:
            # ignore apps
            if not "exec" in app and app["name"] == name:
                self.open_folder.emit(app["apps"])


class TcpServer(QTcpServer):
    """Built-in TCP server so other programs can request a icon list refresh
    or launch an app
    """
    # singnals emitted by network server
    rescan = pyqtSignal()
    launch = pyqtSignal(str)
    message = pyqtSignal(str)
    confirm = pyqtSignal(QTcpSocket, str)
    get_app = pyqtSignal(QTcpSocket)
    stop_app = pyqtSignal()
    app_running = pyqtSignal(int)
    enable_logging = pyqtSignal(bool)

    def __init__(self):
        super(TcpServer, self).__init__()
        self.listen(QHostAddress("0.0.0.0"), CTRL_PORT)
        self.newConnection.connect(self.addConnection)
        self.connections = []

    def addConnection(self):
        clientConnection = self.nextPendingConnection()
        self.connections.append(clientConnection)
        clientConnection.readyRead.connect(self.receiveMessage)
        clientConnection.disconnected.connect(self.removeConnection)
        clientConnection.error.connect(self.socketError)

    def receiveMessage(self):
        # check clients for data
        for s in self.connections:
            if s.canReadLine():
                line = str(s.readLine(), "utf-8").strip()
                if len(line) > 0:
                    cmd = line.split()[0]
                    parm = line[len(cmd):].strip()
                    if cmd == "rescan":
                        self.rescan.emit()
                    elif cmd == "launch":
                        self.launch.emit(parm)
                    elif cmd == "msg":
                        self.message.emit(parm)
                    elif cmd == "confirm":
                        self.confirm.emit(s, parm)
                    elif cmd == "quit":
                        s.write("Bye\n".encode("utf8"))
                        s.close()
                    elif cmd == "get-app":
                        self.get_app.emit(s)
                    elif cmd == "stop-app" or cmd == "stop":
                        self.stop_app.emit()
                    elif cmd == "app-running":
                        self.app_running.emit(int(parm))
                    elif cmd == "logging-start":
                        self.enable_logging.emit(True)
                    elif cmd == "logging-stop":
                        self.enable_logging.emit(False)
                    else:
                        s.write("Unknown command\n".encode("utf8"))
                        print("Unknown command ", cmd)

    def removeConnection(self):
        sock = self.sender()
        if sock in self.connections:
            self.connections.remove(sock)
        if sock is not None:
            sock.deleteLater()

    def socketError(self):
        self.removeConnection()


class LauncherPlugin(QObject):
    def __init__(self, launcher):
        super(LauncherPlugin, self).__init__()
        self.launcher = launcher
        self.translators = []
        self.mainWindow = None

    def exit(self):
        if self.mainWindow:
            self.mainWindow.close()
        for translator in self.translators:
            self.launcher.removeTranslator(translator)

    def installTranslator(self, translator):
        self.launcher.installTranslator(translator)
        self.translators.append(translator)

    def isClosed(self):
        return not (self.mainWindow and self.mainWindow.isVisible())

    def locale(self):
        try: return self.launcher.locale
        except: return QLocale.system()


class LauncherPluginAdapter:
    """Adapter for running lightweight apps as launcher plugins.

    Implements parts of the subprocess.Popen API (poll(), kill(), wait(), returncode)
    in order to keep changes to FtcGuiApplication as minimal as possible
    """
    def __init__(self, launcher, module_script):
        self.returncode = None
        self.plugin = None
        import importlib, re
        module_name = re.search(BASE + "/(.+).py", module_script).group(1).replace("/", ".")
        try:
            module = sys.modules.get(module_name)
            if module is None:
                module = importlib.import_module(module_name)
            self.plugin = module.createPlugin(launcher)
        except Exception as e:
            print(e)
            self.returncode = -1

    def poll(self):
        # Clean up if the plugin is finished but no return code has been set yet
        if self.returncode is None and self.plugin and self.plugin.isClosed():
            self.kill()
        return self.returncode

    def wait(self, timeout=None):
        return self.poll()

    def kill(self):
        if self.plugin:
            self.plugin.exit()
            self.plugin = None
            self.returncode = 0


class VerticalScrollArea(QScrollArea):

    def __init__(self, content, parent=None):
        super(VerticalScrollArea, self).__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameStyle(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        QScroller.grabGesture(self, QScroller.LeftMouseButtonGesture);
        self.setWidget(content)

        
class Launcher(TouchApplication):
    def __init__(self, args):
        super(Launcher, self).__init__(args)
        # category setup also loads the locale
        self.category_setup()
        # TouchApplication.__init__ already applied default style; only override custom themes
        if THEME != "default":
            self.setStyleSheet("file:///" + BASE + "/themes/" + THEME + "/style.qss")
        self.app_process = None
        self._launching = False
        # create TCP server so other programs can request a icon list refresh
        # or launch an app
        self.tcpServer = TcpServer()
        # receive signals from network server
        self.tcpServer.rescan.connect(self.on_rescan)
        self.tcpServer.launch.connect(self.on_launch)
        self.tcpServer.message.connect(self.on_message)
        self.tcpServer.confirm.connect(self.on_confirm)
        self.tcpServer.app_running.connect(self.on_app_running)
        self.tcpServer.enable_logging.connect(self.on_enable_logging)
        self.tcpServer.get_app.connect(self.on_get_app)
        self.tcpServer.stop_app.connect(self.on_stop_app)
        self.log_file = None
        self.popup = None
        self.addWidgets()
        self.exec_()        

    # read locale from /etc/locale
    def locale_read(self):
        loc = None
        try:
            with open("/etc/locale", "r") as f:
                for line in f:
                    # ignore everything behind hash
                    line = line.split('#')[0].strip()
                    if "=" in line:
                        parts = line.split('=')
                        var, val = parts[0].strip(), parts[1].strip()
                        if var == "LC_ALL":
                            # remove quotation marks if present
                            if (val[0] == val[-1]) and val.startswith(("'", '"')):
                                val = parts[1][1:-1]
                            # remove encoding if present
                            loc = val.split('.')[0]
        except:
            pass

        return loc
                        
    def app_is_running(self):
        if self.app_process is None:
            return False
        return self.app_process.poll() is None

    # this signal is received when an app reports it
    # has been launched
    def on_app_running(self, pid):
        # popup may have expired in the meantime
        if self.popup:
            self.popup.close()
            self.popup = None

    # this signal is received when app logging is to be 
    # enabled
    def on_enable_logging(self, on):
        if self.log_file:
            self.log_file.write("Logging stopped at: " + datetime.datetime.now().isoformat() + "\n")
            self.log_file.close()
            self.log_file = None

        if on:
            self.log_file = open("/tmp/app.log", 'w')
            self.log_file.write("Logging started at: " + datetime.datetime.now().isoformat() + "\n")
            self.log_file.flush()

    def settings_file(self):
        return os.path.join(os.path.expanduser("~"), ".launcher.config")

    def settings_save(self):
        config = configparser.RawConfigParser()
        config.add_section('view')
        config.set("view", 'path', self.icons.getPath())

        # save the 'button_launch' option if it exists
        try:
            config.set("view", "button_launch", self.button_launch)
        except AttributeError:
            pass
        
        try:
            with open(self.settings_file(), 'w') as configfile:
                config.write(configfile)
        except:
            pass

    def settings_read(self):
        path = ""
        button_launch = None
        if not os.path.isfile(self.settings_file()):
            return path, button_launch

        config = configparser.RawConfigParser()
        config.read(self.settings_file())

        if config.has_option('view', 'button_launch'):
            button_launch = config.get('view', 'button_launch')
        if config.has_option('view', 'path'):
            path = config.get('view', 'path')
        return path, button_launch

    def settings_load(self):
        if not os.path.isfile(self.settings_file()):
            return False

        path, button_launch = self.settings_read()
        if button_launch is not None:
            self.button_launch = button_launch
            self.icons.setButtonApp(self.button_launch)
        if path:
            self.icons.setPath(path)

        return True

    def launch_app(self, executable, managed, name):
        self.settings_save()

        if self._launching or self.app_is_running():
            return

        # get managed state
        if managed.lower() == "text":
            # text mode apps will be handled by Raphaels new external system
            return

        self._launching = True
        try:
            # run the executable
            self.app_executable = executable

            if managed.lower() == "launcher-plugin":
                # Paint busy feedback before synchronous plugin
                # import/initialization. This will not work properly
                # as the plugin might block in the same thread, but it
                # provides some feedback and could be improved at a
                # later point.
                self.popup = BusyAnimation(parent=self.w)
                self.popup.show()
                QCoreApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
                try:
                    self.app_process = LauncherPluginAdapter(self, executable)
                finally:
                    self.on_busyExpired()
                return

            # assume that we can just launch enything under non-windows
            if platform.system() != 'Windows':
                # give app the current locale
                locale = self.locale.name()
                env = os.environ.copy()
                env["LANGUAGE"] = locale
                env["LANG"] = locale
                env["LC_ALL"] = locale

                if self.log_file:
                    self.log_file.write("Application: " + executable + "\n")
                    self.log_file.write("Application started at: " + datetime.datetime.now().isoformat() + "\n")
                    self.log_file.flush()
                    self.log_master_fd, self.log_slave_fd = pty.openpty()
                    self.app_process = subprocess.Popen(str(executable), env=env, stdout=self.log_slave_fd, stderr=self.log_slave_fd)

                    # start a timer to monitor the ptys
                    self.log_timer = QTimer()
                    self.log_timer.timeout.connect(self.on_log_timer)
                    self.log_timer.start(100)
                else:
                    self.app_process = subprocess.Popen(str(executable), env=env)
            else:
                # under windows assume it's a python script that is
                # to be launched and run that with pythonw (without console)
                os.environ['PYTHONPATH'] = BASE
                self.app_process = subprocess.Popen( ("pythonw", str(executable)) )

            # display some busy icon
            self.popup = BusyAnimation(parent=self.w, process=self.app_process, timeout_s=20)
            self.popup.expired.connect(self.on_busyExpired)
            self.popup.show()
        finally:
            self._launching = False

    def on_log_timer(self):
        # check if process is still alive
        if self.app_is_running():
            if select.select([self.log_master_fd], [], [], 0)[0]:
                output = os.read(self.log_master_fd, 100)
                if output: 
                    self.log_file.write(str(output, "utf-8"))
                    self.log_file.flush()
        else:
            # write good-byte to log
            self.log_file.write("Application ended with return value " + str(self.app_process.returncode) + "\n")
            self.log_file.flush()

            # close any open ptys
            os.close(self.log_master_fd)
            os.close(self.log_slave_fd)

            # remove timer
            self.log_timer = None

    def on_busyExpired(self):
        if self.popup:
            self.popup.close()
            self.popup = None

    def category_setup(self):
        # reload locale
        locale_str = self.locale_read()
        if locale_str is not None:
            self.locale = QLocale(locale_str)
        else:
            self.locale = QLocale.system()

        # this is needed for proper icon sorting, date display ...
        # but may fail if the requested locale isn't present
        try:
            QLocale.setDefault(self.locale)
            locale.setlocale(locale.LC_ALL, self.locale.name() + ".UTF-8")
        except:
            pass

        self.translator = QTranslator()
        self.translator.load(self.locale, os.path.join(BASE, "launcher_"))
        self.installTranslator(self.translator)

        # try to load translations for all plugins
        self.plugin_translator = {}
        for file in os.listdir(os.path.join(BASE, PLUGINS_DIR)):
            if file.endswith(".py"):
                fname = os.path.splitext(os.path.basename(file))[0]
                self.plugin_translator[fname] = QTranslator()
                self.plugin_translator[fname].load(self.locale, os.path.join(BASE, PLUGINS_DIR, fname+"_"))
                self.installTranslator(self.plugin_translator[fname])

        # populate category map now that the i18n is in place. Everything not
        # covered will only show up in the "all" category
        self.category_map = {
            "system":   QCoreApplication.translate("Category", "System"),
            "settings": QCoreApplication.translate("Category", "System"), # deprecated settings category
            "models":   QCoreApplication.translate("Category", "Models"),
            "model":    QCoreApplication.translate("Category", "Models"),
            "tools":    QCoreApplication.translate("Category", "Tools"),
            "tool":     QCoreApplication.translate("Category", "Tools"),
            "demos":    QCoreApplication.translate("Category", "Demos"),
            "demo":     QCoreApplication.translate("Category", "Demos"),
            "tests":    QCoreApplication.translate("Category", "Demos"),   # deprecated "tests" category
            "test":     QCoreApplication.translate("Category", "Demos")    # deprecated "test" category
        }

    def on_rescan(self):
        current_path = self.icons.getPath()
        # re-translate categories as the language app may have triggered this
        self.category_setup()
        # rescan all apps
        self.apps = self.scan_app_dirs()
        self.icons.clearCache()
        target = (self.apps.getFolderList(current_path.split("/")) if current_path else None) or self.apps
        self.icons.setApps(target)

    def on_get_app(self, s):
        if self.app_is_running():
            # only return the <group>/<app>/<exec> part of the path
            app_dir, app_exec_name = os.path.split(self.app_executable)
            app_group, app_dir_name = os.path.split(app_dir)
            app_group_name = os.path.basename(app_group)
            s.write(os.path.join(app_group_name, app_dir_name, app_exec_name).encode("utf8"))
        s.write("\n".encode("utf8"))

    def on_stop_app(self):
        if self.app_is_running():
            self.app_process.kill()
            try:
                self.app_process.wait()
            except Exception:
                pass

    # read a number of entries from the manifest and return them 
    # as a dictionary
    def manifest_import(self, dir, manifest):
        entries = ("managed", "exec", "name", "icon")
        app = AppItem("")
        app["dir"] = dir
        # load all entries from manifest
        for i in entries:
            if manifest.has_option('app', i):
                app[i] = manifest.get('app', i)

        # overwrite with locale specific values
        loc = self.locale.name().split('_')[0].strip().lower()
        for i in entries:
            if manifest.has_option(loc, i):
                app[i] = manifest.get(loc, i)

        # the category needs special treatment as it maps 
        # onto a limited set of pre-defined categories
        if manifest.has_option('app', "category"):
            # cat_id is the untranslated lowercase name which allows us
            # to retranslate if the user changes the language
            app['cat_id'] = manifest.get('app', "category").lower()
            if app['cat_id'] in self.category_map:
                app['category'] = self.category_map[app['cat_id']]

        # replace icon name by actual pixmap
        if 'icon' in app:
            app['icon'] = QPixmap(os.path.join(dir, app['icon']))
        else:
            app['icon'] = Icon("icon_app.png")
                
        return app

    # return a list of directories containing apps
    # searches under /opt/ftc/apps/<group>/<app>
    # the returned list is srted by the name of the apps
    # as stored in the manifest file
    def scan_app_dirs(self):
        loc = self.locale.name().split('_')[0].strip().lower()
        app_base = os.path.join(BASE, "apps")
        # scan for app group dirs first
        app_groups = os.listdir(app_base)
        # then scan for app dirs inside
        root_applist = AppList()
        for i in app_groups:
            try:
                app_group_dirs = os.listdir(os.path.join(app_base, i))
                for a in app_group_dirs:
                    # build full path of the app dir
                    app_dir = os.path.join(app_base, i, a)
                    # check if there's a manifest inside that dir
                    manifestfile = os.path.join(app_dir, "manifest")
                    if os.path.isfile(manifestfile):
                        # get app info
                        manifest = configparser.RawConfigParser()
                        with open(manifestfile, "r", encoding="utf8") as mf:
                            manifest.read_file(mf)

                        app = self.manifest_import(app_dir, manifest) 
                        root_applist.append(app)
            except:
                pass

        # try to apply folder hierarchy from xml file. 
        # if no folder hierarchy exists, build one from the categories
        # embedded in the manifests
        if not root_applist.apply_tree(self.category_map):
            # TODO: Move this into the AppList class
            
            # get categories
            categories = { }
            for i in root_applist:
                if "category" in i:
                    categories[i["category"]] = i["cat_id"]

            # create a folder for each category
            for c in categories:
                folder = FolderItem(c)
                folder["category"] = categories[c]

                # move all apps into the category/folder
                for app in root_applist:
                    if "category" in app and app["category"] == c:
                        folder["apps"].append(app)

                # and remove them from the main app list
                for app in folder["apps"]:
                    if "exec" in app:
                        root_applist.remove(app)

                # append new folder to list of apps.
                # This also prepends the "Up" folder
                root_applist.append(folder)

        root_applist.sort()
        return root_applist

    # walk through the apps tree trying to find a specific app
    def search_app(self, apps, app_dir):
        for app in apps:
            # only real apps contain a "dir" entry. Folders don't
            if "dir" in app:
                if app["dir"] == app_dir:
                    return app
            else:
                # make sure we don't follow the "Up" dir
                if not "up_folder" in app:
                    a = self.search_app(app["apps"], app_dir)
                    if a: 
                        return a
        return None

    def on_launch(self, name):
        # the given name is of the form group/app/executable
        # self.apps contains all dirs of apps like /opt/ftc/apps/group/app
        # we need to match this
        app_dir = os.path.dirname(os.path.join(BASE, "apps", name))

        app = self.search_app(self.apps, app_dir)

        if app and 'exec' in app:
            if 'managed' in app: managed = app['managed']
            else:                managed = "Yes"
                
            self.launch_app(os.path.join(app_dir, app['exec']), managed, app['name'])

    def translations(self):
        # the pylupdate4 program will find these ...
        QCoreApplication.translate("Messages", "Shutting down...")
        QCoreApplication.translate("Messages", "Rebooting...")

    def on_message(self, str):
        str = QCoreApplication.translate("Messages", str)
        MessageDialog(str).exec_()

    def on_confirm(self, sock, str):
        ConfirmationDialog(sock, str).exec_()

    def on_open_folder(self, apps):
        self.icons.setApps(apps)

    def addWidgets(self):
        # scan for available apps
        self.apps = self.scan_app_dirs()
        self.w = TouchTopWidget()
        initial_path, button_launch = self.settings_read()
        initial_apps = (self.apps.getFolderList(initial_path.split("/")) if initial_path else None) or self.apps
        # create icon grid once directly for the target startup folder
        self.icons = IconGrid(initial_apps)
        if button_launch is not None:
            self.button_launch = button_launch
            self.icons.setButtonApp(button_launch)
        self.icons.open_folder.connect(self.on_open_folder)
        self.icons.launch.connect(self.on_launch)
        # connect power button to icon grid
        self.w.power_button_pressed.connect(self.icons.on_power_button)
        # create a scrollarea for the icons
        self.scroll = VerticalScrollArea(self.icons, self.w)
        self.w.addWidget(self.scroll)
        self.w.show()


def install_exception_hook():
    sys._excepthook = sys.excepthook # always save before overriding

    def application_exception_hook(exctype, value, traceback):
        # Let's try to write the problem
        print("Exctype : %s, value : %s traceback : %s"%(exctype, value, traceback))
        # Call the normal Exception hook after (this will probably abort application)
        sys._excepthook(exctype, value, traceback)
        sys.exit(1)

    # Do not forget to our exception hook
    sys.excepthook = application_exception_hook

    
# Only actually do something if this script is run standalone, so we can test our 
# application, but we're also able to import this program without actually running
# any code.
if __name__ == "__main__":

    try:
        install_exception_hook()
        Launcher(sys.argv)
    except Exception as e:
        print(e)
