# SPDX-License-Identifier: GPL-2.0-only
"""Drive two real GTK windows, Rust test processes and ::1 TLS connections."""
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from nekodrop import Adw, Application, Gdk, Gio, GLib, Gtk, Session, Window, clean

errors = []
events = []
children = []


def fail(kind, value, tb):
    traceback.print_exception(kind, value, tb)
    errors.append(value)


sys.excepthook = fail


def pump(until=lambda: False, seconds=7, pause=False):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if errors:
            raise errors[0]
        if until():
            return
        GLib.MainContext.default().iteration(False)
        time.sleep(.002)
    if not pause:
        raise AssertionError(f"Timed out. Last events: {events[-5:]}")


def settle():
    pump(seconds=.47, pause=True)


def capture(name):
    if not os.environ.get("NEKODROP_CAPTURE"):
        return
    settle()
    out = Path(".impeccable/review")
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(["import", "-window", str(window.get_surface().get_xid()),
                    str(out / (name + ".png"))], check=True)


def widget(root, text):
    if isinstance(root, Gtk.Button) and root.get_label() == text:
        return root
    child = root.get_first_child()
    while child:
        if found := widget(child, text):
            return found
        child = child.get_next_sibling()


def click(owner, name):
    pump(lambda: owner.get_visible_dialog() is not None)
    dlg = owner.get_visible_dialog()
    settle()
    button = widget(dlg, name)
    assert button is not None, f"Missing {name} in {dlg}"
    button.emit("clicked")
    pump(lambda: owner.get_visible_dialog() is None)


def close_sheet(owner):
    # Let libadwaita present the sheet before asking it to dismiss.
    settle()
    owner.get_visible_dialog().close()
    pump(lambda: owner.get_visible_dialog() is None)


def local(self):
    proc = subprocess.Popen([sys.argv[1], "--exact", "session::desktop_loopback",
                             "--ignored", "--nocapture"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            env={**os.environ, "NEKODROP_TEST_LOOPBACK_PORT": str(port)})
    children.append(proc)
    return proc


def observe(self, e):
    events.append(e)
    return original(self, e)


def run():
    global port, window
    app = Application()
    app.register(None)
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app.activate()
    window = app.window
    window.notifications = False
    assert window.phase == "off"
    assert clean("x\u202etest\x00") == "x�test�"
    capture("desktop")
    window.choose()
    settle()
    picker = next(w for w in Gtk.Window.list_toplevels()
                  if isinstance(w, Gtk.FileChooserDialog) and w.get_visible())
    picker.response(Gtk.ResponseType.CANCEL)
    settle()
    assert not window.files
    window.control.emit("clicked")
    capture("consent")
    click(window, "Cancel")
    assert not children and not window.session
    with patch("nekodrop.has_ax201_trial", return_value=True):
        window.control.emit("clicked")
        settle()
        dialog = window.get_visible_dialog()
        assert widget(dialog, "Keep Wi-Fi on") and widget(dialog, "Pause Wi-Fi…")
        click(window, "Cancel")
        assert not children and not window.session
        window.control.emit("clicked")
        with patch("nekodrop.Session") as session:
            click(window, "Keep Wi-Fi on")
            session.assert_called_once_with(window.event, True, False, True)
            window.event({"event": "exit", "status": 0})
    trial_app = Application(trial=True)
    trial_app.register(None)
    trial_app.activate()
    trial = trial_app.window
    assert trial.trial and not trial.discover
    trial.control.emit("clicked")
    click(trial, "Cancel")
    assert not children and not trial.session
    trial.close()
    window.preferences()
    capture("settings")
    close_sheet(window)
    settle()
    receiver = Window(app)
    receiver.notifications = False
    port = 0
    receiver.start()
    pump(lambda: receiver.phase == "on")
    port = next(e["port"] for e in events if e["event"] == "receiving")
    assert port > 0
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        first = root / "notes & ideas.txt"
        second = root / "photo.bin"
        first.write_text("Test file for NekoDrop\n")
        second.write_bytes(os.urandom(524288))
        file1, file2 = (Gio.File.new_for_path(str(x)) for x in [first, second])
        link = root / "symlink"
        link.symlink_to(first)
        assert not window.add_files([Gio.File.new_for_path(str(link))])
        capture("invalid")
        drop = next(c for c in window.observe_controllers() if isinstance(c, Gtk.DropTarget))
        assert drop.emit("drop", Gdk.FileList.new_from_list([file1, file2, file2]), 0., 0.)
        assert len(window.files) == 2
        window.remove(first)
        assert len(window.files) == 1
        window.add_files([file1])
        window.control.emit("clicked")
        click(window, "Start AirDrop")
        pump(lambda: window.peers)
        window.deadline = time.monotonic() + 590
        window.timer()
        window.background = True
        window.close()
        assert not window.get_visible() and window.session
        app.activate()
        assert window.get_visible()
        window.background = False
        capture("radar")
        window.list_button.set_active(True)
        capture("list")
        # Reject a stale target at the Rust boundary without sending anything.
        window.session.send("send", target="expired", files=[str(first)])
        pump(lambda: any(e["event"] == "rejected" for e in events))
        assert not receiver.offers
        if window.notice:
            window.hide_notice()
        for action in ("Decline", "Cancel", "Accept"):
            window.devices.get_first_child().emit("clicked")
            if action == "Decline":
                capture("send")
            click(window, "Send")
            pump(lambda: receiver.offers)
            if action == "Cancel":
                settle()
                key = next(iter(window.tasks))
                window.tasks[key]["row"].get_last_child().emit("clicked")
                expected = "Cancelled"
            else:
                if action == "Accept":
                    sender = window
                    window = receiver
                    capture("incoming")
                    window = sender
                click(receiver, action)
                expected = "Sent" if action == "Accept" else "Declined"
            pump(lambda: not window.outgoing and not receiver.offers and receiver.get_visible_dialog() is None)
            assert window.history[0][1] == expected, window.history
            if action != "Accept":
                assert not any(e["event"] == "stored" for e in events)
        pump(lambda: any(e["event"] == "stored" for e in events))
        dest = Path(next(e["folder"] for e in events if e["event"] == "stored"))
        for src in (first, second):
            assert src.read_bytes() == (dest / src.name).read_bytes()
        assert not window.files and receiver.history[0][1] == "Received"
        if window.notice:
            window.hide_notice()
        window.show_history()
        capture("history")
        close_sheet(window)
        window.end()
        receiver.end()
        pump(lambda: all(w.session is None for w in (window, receiver)))
        assert all(p.returncode == 0 for p in children)
        if window.notice:
            window.hide_notice()
        window.radar_button.set_active(True)
        window.event({"event": "error", "message": "Owly Radio1 unavailable. See README.md for local package setup"})
        window.event({"event": "exit", "status": 1})
        capture("error")
        pump(lambda: window.get_visible_dialog() is not None)
        settle()
        widget(window.get_visible_dialog(), "Setup help").emit("clicked")
        settle()
        capture("setup")
        click(window, "Close")
        long_file = root / ("long & untrusted " * 13 + ".txt")
        long_file.write_text("test")
        assert window.add_files([Gio.File.new_for_path(str(long_file))])
        capture("long-file")
        window.clear_files()
        window.set_default_size(395, 626)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        capture("compact-dark")
        window.preferences()
        capture("settings-dark")
        close_sheet(window)
        settle()
        window.close()
        receiver.close()
        print("GTK and Rust localhost passed. Consent, selection, stale device, decline, cancel, two files, byte equality and shutdown.")


original = Window.event
try:
    with patch.object(Session, "launch", local), patch.object(Window, "event", observe), \
            patch("nekodrop.has_ax201_trial", return_value=False):
        run()
finally:
    for child in children:
        if child.poll() is None:
            child.stdin.close()
            child.wait(timeout=6)
