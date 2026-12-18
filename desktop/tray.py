# SPDX-License-Identifier: GPL-2.0-only
"""Optional StatusNotifierItem for desktops with a tray host.

The tray can only present the window. File and radio decisions stay in GTK.
"""
from gi.repository import Gio, GLib

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
PATH = "/StatusNotifierItem"
XML = """<node>
<interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <method name="Activate"><arg type="i"/><arg type="i"/></method>
  <method name="SecondaryActivate"><arg type="i"/><arg type="i"/></method>
  <method name="ContextMenu"><arg type="i"/><arg type="i"/></method>
</interface>
<interface name="com.canonical.dbusmenu">
  <property name="Version" type="u" access="read"/>
  <property name="TextDirection" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <method name="GetLayout">
    <arg type="i"/><arg type="i"/><arg type="as"/>
    <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/>
  </method>
  <method name="GetGroupProperties">
    <arg type="ai"/><arg type="as"/><arg type="a(ia{sv})" direction="out"/>
  </method>
  <method name="Event"><arg type="i"/><arg type="s"/><arg type="v"/><arg type="u"/></method>
  <method name="AboutToShow"><arg type="i"/><arg type="b" direction="out"/></method>
</interface>
</node>"""


class Indicator:
    def __init__(self, app):
        self.app = app
        self.bus = app.get_dbus_connection()
        self.watch = None
        self.objects = []
        self.props = {"Category": "Communications", "Id": "NekoDrop", "Title": "NekoDrop",
                      "Status": "Active", "IconName": app.get_application_id(),
                      "ItemIsMenu": False, "Menu": "/Menu", "Version": 3, "TextDirection": "ltr"}
        self.entries = {0: {"children-display": GLib.Variant("s", "submenu")},
                        1: {"label": GLib.Variant("s", "Show NekoDrop")}}

    def start(self):
        if self.bus and self.watch is None:
            self.watch = Gio.bus_watch_name_on_connection(
                self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE, self.register, None)

    def register(self, bus, name, owner):
        if not self.objects:
            info = Gio.DBusNodeInfo.new_for_xml(XML)
            for path, interface in ((PATH, ITEM), ("/Menu", MENU)):
                self.objects.append(bus.register_object(path, info.lookup_interface(interface),
                                                        self.call, self.get, None))
        bus.call(owner, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                 GLib.Variant("(s)", (PATH,)), None, Gio.DBusCallFlags.NONE, 2000, None, None)

    def stop(self):
        if self.watch is not None:
            Gio.bus_unwatch_name(self.watch)
            self.watch = None
        for obj in self.objects:
            self.bus.unregister_object(obj)
        self.objects.clear()

    def get(self, bus, sender, path, interface, name):
        if name == "Status" and interface == MENU:
            return GLib.Variant("s", "normal")
        sig = {"Menu": "o", "Version": "u", "ItemIsMenu": "b"}.get(name, "s")
        return GLib.Variant(sig, self.props[name])

    def call(self, bus, sender, path, interface, method, parameters, invocation):
        result = None
        args = parameters.unpack()
        if interface == ITEM or (method == "Event" and args[:2] == (1, "clicked")):
            self.app.activate()
        elif method == "AboutToShow":
            result = GLib.Variant("(b)", (False,))
        elif method == "GetGroupProperties":
            rows = [(k, data) for k, data in self.entries.items() if not args[0] or k in args[0]]
            result = GLib.Variant("(a(ia{sv}))", (rows,))
        elif method == "GetLayout":
            child = GLib.Variant("(ia{sv}av)", (1, self.entries[1], []))
            subtree = (0, self.entries[0], [child]) if args[0] == 0 else (1, self.entries[1], [])
            result = GLib.Variant("(u(ia{sv}av))", (1, subtree))
        invocation.return_value(result)
