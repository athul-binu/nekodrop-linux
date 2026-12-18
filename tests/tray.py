# SPDX-License-Identifier: GPL-2.0-only
"""Verify the optional tray interface against an isolated session bus."""
import sys
from pathlib import Path
from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from tray import Indicator, MENU, PATH

app = Gio.Application(application_id="io.github.nekodrop.TrayTest")
app.register(None)
shown = []
app.connect("activate", lambda _: shown.append(True))
tray = Indicator(app)
bus = app.get_dbus_connection()
name = bus.get_unique_name()
tray.register(bus, None, name)


def invoke(path, interface, method, params):
    result = []
    def done(connection, value):
        result.append(value)
    bus.call(name, path, interface, method, params, None, Gio.DBusCallFlags.NONE, 2000, None, done)
    while not result:
        GLib.MainContext.default().iteration(True)
    return bus.call_finish(result[0]).unpack()


props = invoke(PATH, "org.freedesktop.DBus.Properties", "GetAll",
               GLib.Variant("(s)", ("org.kde.StatusNotifierItem",)))[0]
assert props["IconName"] == app.get_application_id() and props["Menu"] == "/Menu"
layout = invoke("/Menu", MENU, "GetLayout", GLib.Variant("(iias)", (0, -1, [])))
assert layout[1][2][0][1]["label"] == "Show NekoDrop"
invoke("/Menu", MENU, "Event", GLib.Variant("(isvu)", (1, "clicked", GLib.Variant("s", ""), 0)))
assert shown == [True]
tray.stop()
print("Tray properties, menu and activation passed on a private bus.")
