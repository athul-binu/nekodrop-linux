#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""NekoDrop for Linux. The window never owns a radio or listens on a socket."""
import os
import stat
import sys
import time
import unicodedata
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from bridge import HERE, Session, has_ax201_trial
from radar import Radar
from tray import Indicator

APP_ID = "io.github.nekodrop.Linux"
INBOX = Path.home() / "Downloads" / "NekoDrop"
CENTER = Gtk.Align.CENTER
VERTICAL = Gtk.Orientation.VERTICAL
TERMINAL = {"sent": "Sent", "failed": "Send failed", "cancelled": "Cancelled",
            "declined": "Declined", "refused": "Refused"}


def clean(value, limit=256):
    # No markup, control characters or bidirectional overrides from the network.
    text = str(value or "")
    safe = "".join("�" if unicodedata.category(c).startswith("C") or c in "\u2028\u2029"
                   else c for c in text[:limit])
    return safe + ("…" if len(text) > limit else "")


def size(n):
    return GLib.format_size(n) if isinstance(n, int) and n >= 0 else "Size unknown"


def label(text="", styles="", expand=False, wrap=False):
    item = Gtk.Label(label=text, xalign=0, css_classes=styles.split(), hexpand=expand,
                     wrap=wrap, wrap_mode=Pango.WrapMode.WORD_CHAR)
    if expand and not wrap:
        item.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        item.set_max_width_chars(30)
    return item


def box(*children, gap=8, vertical=False, **props):
    view = Gtk.Box(spacing=gap, **props)
    if vertical:
        view.set_orientation(VERTICAL)
    for child in children:
        view.append(child)
    return view


def clear(view):
    while (first := view.get_first_child()) is not None:
        view.remove(first)


def icon(name, pixels=18):
    image = Gtk.Image.new_from_icon_name(name + "-symbolic")
    image.set_pixel_size(pixels)
    return image


def button(symbol, title, clicked, style="flat", text="", pixels=18):
    b = Gtk.Button(css_classes=style.split(), valign=CENTER, tooltip_text=title)
    b.update_property([Gtk.AccessibleProperty.LABEL], [title])
    if text:
        b.set_child(box(icon(symbol, pixels), label(text), gap=6, halign=CENTER))
    else:
        b.set_child(icon(symbol, pixels))
    b.connect("clicked", lambda _: clicked())
    return b


def scroll(child, height=-1):
    s = Gtk.ScrolledWindow(child=child, hscrollbar_policy=Gtk.PolicyType.NEVER)
    if height > 0:
        s.set_propagate_natural_height(True)
        s.set_max_content_height(height)
    return s


def file_list(files):
    rows = box(vertical=True)
    for name, count in files:
        line = label(clean(name), "strong", True, True)
        line.set_selectable(True)
        rows.append(box(line, label(size(count), "quiet small")))
    return scroll(rows, 165)


def drop_on(widget, select):
    target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
    target.connect("drop", lambda _, value, x, y: select(value.get_files()))
    widget.add_controller(target)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="NekoDrop", default_width=472,
                         default_height=708, css_classes=["main"])
        self.trial = getattr(app, "trial", False)
        self.trial_used = False
        self.concurrent = False
        self.files = {}
        self.peers = {}
        self.tasks = {}
        self.offers = {}
        self.history = []
        self.outgoing = None
        self.session = self.error = self.notice = None
        self.phase = "off"
        self.deadline = 0
        self.quitting = False
        self.discover = not self.trial
        self.notifications = True
        self.background = False
        self.beacon_warning = False
        self.radar = Radar()
        self.network = label("", "live small time")
        self.network.set_visible(False)
        self.top = self.header()
        folder = button("nd-folder", "Open received files", self.open_inbox,
                        "flat quiet", "Downloads/NekoDrop", 17)
        open_button = button("nd-open", "Open inbox in Files", self.open_inbox,
                             "flat accent", "Open folder", 15)
        footer = box(folder, Gtk.Box(hexpand=True), open_button,
                     height_request=49, css_classes=["inbox"])
        body = box(self.toolbar(), self.stage(), self.tray(), vertical=True, gap=14,
                   margin_top=16, margin_bottom=18, margin_start=20, margin_end=20)
        self.message = label("", "small strong", True, True)
        self.banner = box(self.message, button("nd-close", "Dismiss", self.hide_notice, pixels=14),
                          css_classes=["notice"], visible=False)
        content = scroll(body)
        content.set_vexpand(True)
        content.set_min_content_width(365)
        content.set_min_content_height(365)
        self.set_content(box(self.top, content, self.banner, footer, vertical=True, gap=0))
        drop_on(self, self.add_files)
        self.connect("close-request", self.closing)
        self.refresh()
        GLib.timeout_add_seconds(1, self.timer)

    def header(self):
        header = Adw.HeaderBar(css_classes=["top"], title_widget=Gtk.Box())
        # The brand already contains the app icon. Respect left/right controls.
        layout = self.get_settings().get_property("gtk-decoration-layout")
        header.set_decoration_layout(":".join(",".join(b for b in side.split(",")
                                     if b in ("maximize", "minimize", "close"))
                                     for side in layout.split(":")))
        mark = Gtk.Image.new_from_file(str(HERE / "assets/nekodrop.png"))
        mark.set_pixel_size(27)
        brand = box(mark, label("NekoDrop", "brand"), gap=9, margin_start=7)
        header.pack_start(brand)
        header.pack_end(button("nd-settings", "Settings", self.preferences, pixels=19))
        header.pack_end(button("nd-history", "Transfer history", self.show_history, pixels=20))
        header.pack_end(self.network)
        return header

    def toolbar(self):
        self.radar_button = Gtk.ToggleButton(active=True, css_classes=["flat"])
        self.list_button = Gtk.ToggleButton(css_classes=["flat"])
        self.list_button.set_group(self.radar_button)
        for b, name, glyph in [(self.radar_button, "Radar", "nd-radar"),
                               (self.list_button, "List", "nd-list")]:
            b.set_child(box(icon(glyph, 16), label(name), gap=5))
            b.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.list_button.connect("toggled", lambda _: self.render_peers())
        self.nearby = label("Nearby devices", "section", True)
        return box(self.nearby, box(self.radar_button, self.list_button, gap=0,
                                    css_classes=["segments"]))

    def stage(self):
        self.headline = label("", "heading", wrap=True)
        self.hint = label("", "quiet", wrap=True)
        for item in (self.headline, self.hint):
            item.set_halign(CENTER)
            item.set_justify(Gtk.Justification.CENTER)
            item.set_margin_start(14)
            item.set_margin_end(14)
        self.control = Gtk.Button(halign=CENTER, margin_top=10, css_classes=["cta"])
        self.control.connect("clicked", self.control_session)
        self.prompt = box(self.headline, self.hint, self.control, vertical=True,
                          gap=6, margin_bottom=22)
        overlay = Gtk.Overlay(child=self.radar, vexpand=True)
        self.nodes = Gtk.Grid(row_homogeneous=True, column_homogeneous=True,
                              margin_start=8, margin_end=8, margin_top=7, margin_bottom=7)
        overlay.add_overlay(self.nodes)
        self.devices = box(vertical=True, gap=4, margin_start=12, margin_end=12,
                           margin_top=12, margin_bottom=12)
        self.views = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.views.add_named(overlay, "radar")
        self.views.add_named(scroll(self.devices), "list")
        self.progress = box(vertical=True, gap=9)
        self.transfers = scroll(self.progress, 122)
        self.transfers.set_visible(False)
        self.transfers.set_margin_start(16)
        self.transfers.set_margin_end(16)
        self.transfers.set_margin_bottom(13)
        return box(self.views, self.prompt, self.transfers, vertical=True, gap=0,
                   css_classes=["stage"], overflow=Gtk.Overflow.HIDDEN, vexpand=True)

    def tray(self):
        self.file_rows = box(vertical=True, gap=2)
        self.file_scroll = scroll(self.file_rows, 112)
        self.summary = label("Drop files here", "strong", True)
        self.details = label("Select one or more files", "small quiet", True)
        self.remove_all = button("nd-clear", "Clear selection", self.clear_files)
        self.add = button("nd-plus", "Add files", self.choose, "add", "Add files", 16)
        glyph = icon("nd-files", 26)
        glyph.add_css_class("accent")
        self.file_box = box(box(glyph, box(self.summary, self.details, vertical=True, gap=3,
                                           valign=CENTER), self.remove_all, self.add, gap=11),
                            self.file_scroll, vertical=True, gap=9, css_classes=["tray"])
        self.render_files()
        return self.file_box

    def choose(self, peer=None):
        chooser = Gtk.FileDialog(title="Choose files to send", accept_label="Add files")
        def chosen(dialog, result):
            try:
                items = dialog.open_multiple_finish(result)
            except GLib.Error as err:
                if not err.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED):
                    self.toast(err.message)
                return
            if self.add_files(items) and peer:
                self.offer_send(peer)
        chooser.open_multiple(self, None, chosen)

    def add_files(self, choices):
        if self.outgoing:
            self.toast("Wait for the current send to finish.")
            return False
        try:
            additions = {}
            for item in choices:
                name = item.get_path()
                if not name:
                    raise ValueError("Choose files stored on this computer.")
                name.encode("utf-8")
                path = Path(name)
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError("Only regular files can be sent. Skip folders and links.")
                additions[path] = info.st_size
            if not additions:
                return False
        except (OSError, ValueError) as err:
            self.toast(clean(err))
            return False
        self.files.update(additions)
        self.render_files()
        return True

    def clear_files(self):
        self.files.clear()
        self.render_files()

    def remove(self, path):
        self.files.pop(path, None)
        self.render_files()

    def render_files(self):
        clear(self.file_rows)
        count = len(self.files)
        self.remove_all.set_visible(bool(count))
        self.file_scroll.set_visible(bool(count))
        self.file_box.set_sensitive(not self.outgoing)
        if not count:
            self.file_box.remove_css_class("full")
            self.summary.set_text("Drop files here")
            self.details.set_text("Select one or more files")
            return
        self.file_box.add_css_class("full")
        self.summary.set_text(f"{count} file{'s' if count != 1 else ''} selected")
        self.details.set_text(size(sum(self.files.values())))
        for path, count in self.files.items():
            title = label(clean(path.name), "", True)
            title.set_tooltip_text(clean(path, 1024))
            self.file_rows.append(box(title, label(size(count), "small quiet"),
                                      button("nd-close", "Remove file", lambda p=path: self.remove(p), pixels=13)))

    def render_peers(self):
        if len(self.peers) > 4 and not self.list_button.get_active():
            self.list_button.set_active(True)
            return
        as_list = self.list_button.get_active() or len(self.peers) > 4
        self.radar_button.set_sensitive(len(self.peers) <= 4)
        self.views.set_visible_child_name("list" if as_list else "radar")
        clear(self.nodes)
        clear(self.devices)
        self.nodes.set_visible(bool(self.peers))
        self.radar.update(not as_list and self.phase == "on" and self.discover, bool(self.peers))
        if not self.peers:
            art = icon("nd-list", 44)
            art.add_css_class("accent")
            self.devices.append(box(art, label("No devices nearby" if self.phase == "on" else "No devices listed", "quiet"),
                                    vertical=True, gap=12, halign=CENTER, valign=CENTER, vexpand=True))
            return
        # Keep the center column free for the local laptop.
        self.nodes.attach(Gtk.Box(hexpand=True, vexpand=True), 1, 0, 1, 1)
        if len(self.peers) == 1:
            self.nodes.attach(Gtk.Box(hexpand=True, vexpand=True), 2, 0, 1, 1)
        for n, peer in enumerate(self.peers.values()):
            name = clean(peer["name"]) or "Apple device"
            model = clean(peer.get("model"))
            sym = "nd-tablet" if "iPad" in model else "nd-laptop" if "Mac" in model else "nd-phone"
            title = label(name, "strong", True)
            token = peer["targetId"]
            btn = Gtk.Button(tooltip_text=f"Send to {name}", css_classes=["flat", "listrow" if as_list else "device"])
            btn.connect("clicked", lambda _, t=token: self.offer_send(t))
            drop_on(btn, lambda files, t=token: self.drop_to(files, t))
            glyph = icon(sym, 24)
            if as_list:
                btn.set_child(box(glyph, box(title, label(model or "AirDrop", "quiet small", True),
                                             vertical=True, gap=3), icon("nd-next", 16), gap=12))
                self.devices.append(btn)
            else:
                glyph.set_halign(CENTER)
                glyph.add_css_class("disc")
                title.set_xalign(.5)
                title.set_max_width_chars(13)
                btn.set_child(box(glyph, title, gap=4, vertical=True))
                btn.set_valign(CENTER)
                self.nodes.attach(btn, (n % 2)*2, n//2, 1, 1)

    def drop_to(self, files, token):
        if self.add_files(files):
            self.offer_send(token)
        return True

    def refresh(self):
        on = self.phase == "on"
        self.network.set_visible(on)
        self.control.set_sensitive(self.phase in ("off", "on"))
        if on:
            self.control.set_css_classes(["cta", "stop"])
            self.control.set_child(box(icon("nd-stop", 15), label("Stop AirDrop")))
            if not self.discover:
                title, hint = "Ready to receive", "Choose NekoDrop on the sending device."
            elif self.peers:
                title, hint = "Choose a device", "Select a device to send files. You can also receive."
            else:
                title = "Looking for devices…"
                hint = "Choose NekoDrop to receive. To send, set your iPhone to Everyone for 10 Minutes."
                if self.beacon_warning:
                    hint = "Open the AirDrop sheet on your iPhone. Automatic wake is unavailable."
        else:
            self.control.set_css_classes(["cta", "suggested-action"])
            title, hint = {
                "off": ("AirDrop is off", "Start a session to send and receive files."),
                "starting": ("Starting AirDrop…", "Connecting to the Wi-Fi adapter."),
                "stopping": ("Ending session…", "Waiting for the Wi-Fi connection check."),
            }[self.phase]
            self.control.set_child(box(icon("nd-radio", 18), label("Start AirDrop")) if self.phase == "off"
                                   else Gtk.Spinner(spinning=True))
        if self.trial:
            if self.phase == "off":
                if self.trial_used:
                    title, hint = "Test finished", "Close this window to return to regular NekoDrop."
                    self.control.set_child(label("Close"))
                else:
                    title, hint = "Keep Wi-Fi connected", "Experimental AX201 session · AirDrop on channel 6"
                    self.control.set_child(label("Start test"))
            elif on and not self.discover:
                hint = "AX201 test · Choose NekoDrop on your iPhone."
            elif self.phase == "starting":
                hint = "Checking the second channel…"
        elif self.concurrent and self.phase == "starting":
            hint = "Check for an Ubuntu prompt while the second channel starts."
        self.headline.set_text(title)
        self.hint.set_text(hint)
        self.timer()
        self.render_peers()

    def timer(self):
        if self.phase == "on":
            left = max(0, int(self.deadline - time.monotonic()))
            mode = "Wi-Fi on" if self.concurrent or self.trial else "Active"
            self.network.set_text(f"{mode}  {left // 60}:{left % 60:02d}" if self.deadline else mode)
        return True

    def toast(self, message):
        if self.offers or self.get_visible_dialog():
            return
        self.hide_notice()
        self.message.set_text(clean(message, 140))
        self.banner.set_visible(True)
        self.notice = GLib.timeout_add_seconds(5, self.hide_notice)

    def hide_notice(self):
        if self.notice is not None:
            GLib.source_remove(self.notice)
        self.notice = None
        self.banner.set_visible(False)
        return GLib.SOURCE_REMOVE

    def alert(self, heading, body, confirm=None, callback=None, extra=None, cancel="Cancel"):
        self.hide_notice()
        dialog = Adw.AlertDialog(heading=heading, body=body, heading_use_markup=False,
                                 body_use_markup=False, close_response="cancel", default_response="cancel")
        dialog.add_response("cancel", cancel if confirm else "Close")
        if extra:
            dialog.set_extra_child(extra)
        if confirm:
            dialog.add_response("yes", confirm)
            dialog.set_response_appearance("yes", Adw.ResponseAppearance.SUGGESTED)
        if callback:
            dialog.connect("response", lambda d, response: callback(response == "yes"))
        dialog.present(self)
        return dialog

    def control_session(self, *_):
        if self.phase == "off":
            if self.trial:
                if self.trial_used:
                    self.close()
                else:
                    self.alert("Start the AX201 test?",
                               "AirDrop will use a second channel for up to 10 minutes. Wi-Fi may still stall. "
                               "The test stops if the second channel is unavailable. Accept only files you expect.",
                               "Start test", lambda yes: self.start() if yes else None)
                return
            if has_ax201_trial():
                dialog = self.alert("Keep Wi-Fi on during AirDrop?",
                    "Experimental on this Intel AX201. Ubuntu may ask you to authorize a temporary helper. "
                    "If the second channel fails, AirDrop stops. Wi-Fi may still slow down.\n\n"
                    "Nearby devices can see NekoDrop for up to 10 minutes. Only accept files you expect.",
                    "Keep Wi-Fi on")
                dialog.add_response("pause", "Pause Wi-Fi…")
                dialog.connect("response", self.choose_mode)
            else:
                self.confirm_pause()
        elif self.phase == "on":
            self.stop()

    def choose_mode(self, dialog, response):
        if response == "yes":
            self.start(concurrent=True)
        elif response == "pause":
            GLib.idle_add(self.confirm_pause)

    def confirm_pause(self):
        self.alert("Pause Wi-Fi for AirDrop?",
                   "This laptop uses its Wi-Fi adapter for AirDrop. Your connection may drop for up to 10 minutes. "
                   "Stop the session anytime to reconnect.\n\nNearby devices can see NekoDrop. You decide which files to accept.",
                   "Start AirDrop", lambda yes: self.start() if yes else None)

    def start(self, concurrent=False):
        if self.session:
            return
        self.trial_used = self.trial
        self.concurrent = concurrent
        self.phase = "starting"
        self.deadline = 0
        self.beacon_warning = False
        self.error = None
        self.hide_notice()
        try:
            self.session = Session(self.event, self.discover, self.trial, self.concurrent)
        except OSError as error:
            self.phase = "off"
            self.alert("Couldn’t start NekoDrop", clean(error))
        self.refresh()

    def stop(self, quit_after=False):
        if self.tasks or self.offers or self.outgoing:
            self.alert("Stop transfers?", "Ending this session interrupts unfinished transfers.",
                       "Stop AirDrop", lambda yes: self.end(quit_after) if yes else None)
        else:
            self.end(quit_after)

    def end(self, quit_after=False):
        if self.session:
            self.phase = "stopping"
            self.quitting = quit_after
            self.session.send("quit")
            self.refresh()

    def closing(self, *_):
        if not self.session:
            return False
        if self.background and self.phase == "on":
            self.set_visible(False)
            self.notify_user("AirDrop is active", "Reopen NekoDrop to stop the session.")
        elif self.phase != "stopping":
            self.stop(True)
        return True

    def offer_send(self, token):
        if self.outgoing:
            self.toast("A send is already in progress.")
            return
        peer = next((p for p in self.peers.values() if p["targetId"] == token), None)
        if not peer or self.phase != "on":
            self.toast("This device is no longer available.")
            return
        if not self.files:
            self.choose(token)
            return
        name = clean(peer["name"]) or "Apple device"
        paths = self.files.copy()
        session = self.session

        def decision(yes):
            if not yes or session is not self.session or self.phase != "on" or self.outgoing:
                return
            self.outgoing = (name, [p.name for p in paths])
            self.file_box.set_sensitive(False)
            session.send("send", target=token, files=[str(p) for p in paths])

        self.alert(f"Send to {name}?", "Device names are unverified. Check the recipient before sending.",
                   "Send", decision, file_list((p.name, n) for p, n in paths.items()))

    def incoming(self, event):
        key = event["id"]
        if self.phase != "on" or len(self.offers) >= 3:
            self.session.send("answer", id=key, accept=False)
            return
        name = clean(event.get("sender")) or "Unknown device"
        files = [(f.get("name"), f.get("size")) for f in event["files"]]
        self.task(key, name, [clean(n) for n, _ in files])

        def decision(yes):
            if self.offers.pop(key, None) is not None and self.session:
                self.session.send("answer", id=key, accept=yes)
                self.withdraw(key)

        self.present()
        count = len(files)
        self.offers[key] = self.alert(f"Receive from {name}?",
            f"{count} file{'s' if count != 1 else ''} · {size(event.get('total'))}\n"
            "Only accept files you expect. The sender’s name is unverified.",
            "Accept", decision, file_list(files), cancel="Decline")
        self.notify_user("Incoming AirDrop", "Open NekoDrop to accept or decline.", key)

    def dismiss_offer(self, key):
        dialog = self.offers.pop(key, None)
        if dialog:
            dialog.force_close()
            self.withdraw(key)

    def task(self, key, name, names):
        title = label("", "strong", True)
        status = label("Waiting for approval", "quiet small time", True)
        bar = Gtk.ProgressBar()
        def cancel():
            if self.session:
                self.session.send("cancel", id=key)
        cancel_button = button("nd-close", "Cancel transfer", cancel, pixels=14)
        row = box(box(title, bar, status, vertical=True, gap=5, hexpand=True), cancel_button, css_classes=["queue"])
        self.progress.append(row)
        self.transfers.set_visible(True)
        file = clean(names[0]) if len(names) == 1 else f"{len(names)} files"
        title.set_text(f"{'To' if key.startswith('s') else 'From'} {name} · {file}")
        title.set_tooltip_text(title.get_text())
        self.tasks[key] = dict(title=title.get_text(), row=row, bar=bar, status=status, started=None)

    def advance(self, key, event, action):
        task = self.tasks.get(key)
        if not task:
            return
        if action in ("asking", "accepted", "finishing"):
            task["status"].set_text({"asking": "Waiting for acceptance", "accepted": "Waiting for files",
                                    "finishing": "Finishing…"}[action])
            return
        now = time.monotonic()
        if task["started"] is None:
            task["started"] = now
        done, total = event.get("done", 0), event.get("total")
        fraction = min(1, done/total) if total else 0
        if total:
            task["bar"].set_fraction(fraction)
        else:
            task["bar"].pulse()
        seconds = now - task["started"]
        rate = f" · {size(int(done / seconds))}/s" if seconds > .15 else ""
        measure = f"{int(fraction*100)}% · {size(done)} of {size(total)}" if total else size(done)
        task["status"].set_text(f"{action.capitalize()} · {measure}{rate}")

    def finish(self, key, result, detail=None):
        task = self.tasks.pop(key, None)
        if not task:
            return
        self.progress.remove(task["row"])
        self.transfers.set_visible(bool(self.tasks))
        self.history.insert(0, (time.strftime("%H:%M"), result, task["title"], clean(detail)))
        del self.history[100:]
        if key.startswith("s"):
            self.outgoing = None
            self.file_box.set_sensitive(True)
            if result == "Sent":
                self.clear_files()
        if self.phase == "on":
            self.toast(result + (" · " + clean(detail, 72) if detail else ""))
            self.notify_user(result, "View details in NekoDrop.")

    def event(self, e):
        kind, key = e["event"], e.get("id")
        if self.trial:
            # Only report phase changes and counters to the local test supervisor.
            if kind in ("lease", "asked", "stored", "restoring", "exit", "lost", "error"):
                print("Trial", kind, flush=True)
            elif kind == "receiving" and e.get("on"):
                print("Trial ready", flush=True)
            elif kind == "incoming" and isinstance(e.get("done"), int):
                print("Trial bytes", e["done"], flush=True)
            elif kind == "answered":
                print("Trial decision", "accepted" if e.get("how") == "accepted" else "declined", flush=True)
        if kind == "lease":
            self.deadline = time.monotonic() + e["seconds"]
        elif kind == "receiving" and e["on"] and self.phase == "starting":
            self.phase = "on"
            self.refresh()
        elif kind == "looking":
            self.beacon_warning = bool(e.get("why")) and not e.get("beacon")
            self.refresh()
        elif kind in ("peer", "peer_gone"):
            if kind == "peer" and self.discover:
                self.peers[key] = e
            else:
                self.peers.pop(key, None)
            self.refresh()
        elif kind == "asked":
            self.incoming(e)
        elif kind == "answered":
            self.dismiss_offer(key)
            if e["how"] == "accepted":
                self.advance(key, e, "accepted")
            else:
                self.finish(key, {"expired": "Request expired", "left": "Sender left"}.get(e["how"], "Declined"))
        elif kind == "incoming":
            self.advance(key, e, "receiving")
        elif kind == "lost":
            self.finish(key, "Receive stopped", e.get("reason"))
        elif kind == "stored":
            self.finish(key, "Received", ", ".join(e["names"]))
            if self.trial:
                self.toast("File received. The Wi-Fi test will end in 15 seconds.")
                GLib.timeout_add_seconds(15, self.finish_trial)
        elif kind == "send" and self.outgoing:
            if key not in self.tasks:
                self.task(key, *self.outgoing)
            state = e["state"]
            if state in TERMINAL:
                self.finish(key, TERMINAL[state], e.get("detail") or e.get("reason"))
            else:
                self.advance(key, e, state)
        elif kind == "rejected":
            if e.get("action") == "send":
                self.outgoing = None
                self.file_box.set_sensitive(True)
            if e.get("action") == "answer":
                self.finish(key, "Request expired")
            self.toast(e["message"])
        elif kind == "restoring":
            self.phase = "stopping"
            self.refresh()
        elif kind == "error":
            self.error = clean(e["message"], 800)
        elif kind == "exit":
            self.session = self.outgoing = None
            self.file_box.set_sensitive(True)
            self.phase = "off"
            self.peers.clear()
            for offer in list(self.offers):
                self.dismiss_offer(offer)
            for transfer in list(self.tasks):
                self.finish(transfer, "Session ended")
            self.refresh()
            if e["status"] or self.error:
                self.quitting = False
                self.present()
                if (self.error or "").startswith("Owly Radio1 unavailable"):
                    self.alert("Can’t reach the Wi-Fi service",
                               "NekoDrop needs the local Owly service to start AirDrop. Close any other session and try again.",
                               "Setup help", lambda yes: self.setup_help() if yes else None, cancel="Close")
                else:
                    self.alert("AirDrop stopped", self.error or "The transfer engine closed unexpectedly. Check Wi-Fi in Settings.")
            elif self.quitting or not self.get_visible():
                self.notify_user("AirDrop ended", "The session has closed.")
                self.close()
            else:
                self.toast("Session ended")
        return GLib.SOURCE_REMOVE

    def finish_trial(self):
        if self.phase == "on" and not (self.tasks or self.offers or self.outgoing):
            self.end()
        return GLib.SOURCE_REMOVE

    def withdraw(self, key):
        if self.get_application().get_dbus_connection():
            self.get_application().withdraw_notification(key)

    def notify_user(self, heading, body, key="status"):
        app = self.get_application()
        if self.notifications and app.get_dbus_connection() and not self.is_active():
            note = Gio.Notification.new(heading)
            note.set_body(body)
            note.set_default_action("app.show")
            app.send_notification(key, note)

    def open_inbox(self):
        try:
            INBOX.mkdir(mode=0o700, parents=True, exist_ok=True)
            if INBOX.is_symlink() or not INBOX.is_dir():
                raise ValueError("Check the NekoDrop folder in Downloads.")
            Gio.AppInfo.launch_default_for_uri(INBOX.as_uri(), None)
        except (OSError, GLib.Error, ValueError) as err:
            self.alert("Couldn’t open Downloads", clean(err))

    def setup_help(self):
        def guide(yes):
            if yes:
                try:
                    Gio.AppInfo.launch_default_for_uri((HERE.parent / "README.md").as_uri(), None)
                except GLib.Error as err:
                    self.alert("Couldn’t open the guide", clean(err))
        self.alert("Set up Owly",
                   "Owly is the system service that lets NekoDrop use the Wi-Fi adapter. "
                   "Sign in locally and check that Wi-Fi is enabled. If Owly is installed, restart the computer and try again.\n\n"
                   "On a new computer, review the helper setup section of the local guide before installing anything.",
                   "Open guide", guide, cancel="Close")

    def sheet(self, title, content):
        self.hide_notice()
        dialog = Adw.Dialog(title=title, content_width=410, content_height=440)
        layout = Adw.ToolbarView()
        layout.add_top_bar(Adw.HeaderBar())
        layout.set_content(scroll(content))
        dialog.set_child(layout)
        dialog.present(self)
        return dialog

    def preferences(self):
        group = Adw.PreferencesGroup(css_classes=["settings"])
        for prop, title, subtitle in [
            ("discover", "Find nearby devices", "Switch off to receive only. Your laptop stays visible during a session."),
            ("notifications", "Desktop notifications", "Show transfer updates when the window is inactive."),
            ("background", "Keep receiving on close", "While AirDrop is active, closing hides the window. Reopen NekoDrop to stop.")]:
            row = Adw.SwitchRow(title=title, subtitle=subtitle, active=getattr(self, prop))
            row.connect("notify::active", self.change, prop)
            group.add(row)
        note = label("Settings and transfer history last until you quit. Each session ends automatically within 10 minutes.",
                     "quiet small", wrap=True)
        self.sheet("Settings", box(group, note, vertical=True, gap=14, margin_start=16, margin_end=16,
                                   margin_top=12, margin_bottom=16))

    def change(self, row, _, prop):
        setattr(self, prop, row.get_active())
        if prop == "discover" and self.session:
            if not self.discover:
                self.peers.clear()
            self.session.send("look", on=self.discover)
            self.refresh()

    def show_history(self):
        rows = box(vertical=True, gap=15, margin_start=22, margin_end=22, margin_top=15, margin_bottom=15)
        dialog = self.sheet("Transfer history", rows)
        if not self.history:
            rows.append(Adw.StatusPage(title="No transfers yet", icon_name="nd-history-symbolic",
                                       description="Completed transfers appear here until you quit."))
            return
        for timestamp, result, title, detail in self.history:
            rows.append(box(label(result, "strong", True), label(timestamp, "small quiet time")))
            rows.append(label(title, wrap=True))
            if detail:
                rows.append(label(detail, "quiet small", wrap=True))
            rows.append(Gtk.Separator())
        def erase():
            self.history.clear()
            dialog.close()
        rows.append(button("nd-clear", "Clear history", erase, "flat", "Clear history"))


class Application(Adw.Application):
    def __init__(self, trial=False, start_trial=False):
        self.trial = trial
        self.start_trial = trial and start_trial
        super().__init__(application_id=APP_ID + ".AX201" if trial else APP_ID)
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        theme.add_search_path(str(HERE / "assets"))
        Gtk.Window.set_default_icon_name(APP_ID)
        self.style = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.style,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        manager = Adw.StyleManager.get_default()
        manager.connect("notify::dark", self.restyle)
        self.restyle(manager)
        for name, command, keys in [
            ("show", lambda: self.activate(), []),
            ("files", lambda: self.window.choose(), ["<Control>o"]),
            ("history", lambda: self.window.show_history(), ["<Control>h"]),
            ("settings", lambda: self.window.preferences(), ["<Control>comma"]),
            ("close", lambda: self.window.close(), ["<Control>w"]),
        ]:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, run=command: run())
            self.add_action(action)
            self.set_accels_for_action("app." + name, keys)

    def restyle(self, manager, *_):
        css = (HERE / "style.css").read_bytes()
        if manager.get_dark():
            css += (HERE / "dark.css").read_bytes()
        self.style.load_from_data(css)
        if self.window:
            self.window.radar.queue_draw()

    def do_activate(self):
        if not self.window:
            self.window = Window(self)
            self.tray = Indicator(self)
            self.tray.start()
        self.window.present()
        if self.start_trial:
            self.start_trial = False
            GLib.idle_add(self.window.start)

    def do_shutdown(self):
        if self.window:
            self.tray.stop()
        Adw.Application.do_shutdown(self)


if __name__ == "__main__":
    if os.geteuid() == 0:
        sys.exit("Run NekoDrop as your desktop user.")
    GLib.set_application_name("NekoDrop")
    GLib.set_prgname(APP_ID)
    start = sys.argv[1:] == ["--ax201-trial", "--start"]
    trial = start or sys.argv[1:] == ["--ax201-trial"]
    sys.exit(Application(trial, start).run(sys.argv[:1] if trial else sys.argv))
