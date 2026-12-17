"""Display the local notification archive and its screenshot actions."""

from functools import lru_cache
from pathlib import Path
import sqlite3
import subprocess

import gi
gi.require_version("GioUnix", "2.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GioUnix, GLib, Gtk, Pango

from notification_archive import clear_history, saved_notifications


@lru_cache(maxsize=128)
def app_icon(app_name, desktop_entry, fallback_icon):
    known = {"Screenshot": "camera-photo", "Battery": "battery",
             "Now Playing": "audio-x-generic"}
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    if app_name in known:
        icon = Gio.ThemedIcon.new(known[app_name])
        if theme.has_gicon(icon):
            return icon

    for name in (desktop_entry, app_name, app_name.lower()):
        if not name or "/" in name:
            continue
        try:
            desktop = GioUnix.DesktopAppInfo.new(name.removesuffix(".desktop") + ".desktop")
        except TypeError:
            continue
        if desktop and desktop.get_icon():
            return desktop.get_icon()
    if app_name:
        for app in Gio.AppInfo.get_all():
            if app.get_display_name().casefold() == app_name.casefold() and app.get_icon():
                return app.get_icon()

    if fallback_icon:
        file = Path(fallback_icon)
        if file.is_absolute() and file.is_file():
            return Gio.FileIcon.new(Gio.File.new_for_path(str(file)))
        if theme.has_icon(fallback_icon):
            return Gio.ThemedIcon.new(fallback_icon)
    return Gio.ThemedIcon.new("preferences-system-notifications-symbolic")


def display_text(value):
    if not value:
        return ""
    try:
        parsed = Pango.parse_markup(value, -1, "\0")
        return parsed.text
    except GLib.Error:
        return value


def screenshot_path(entry):
    if entry.get("app_name") != "Screenshot":
        return None
    path = Path(entry.get("app_icon") or "")
    if (path.is_absolute() and path.parent.name == "Screenshots"
            and path.name.startswith("Screenshot-") and path.suffix == ".png"
            and path.is_file()):
        return path
    return None


def open_path(_button, path):
    try:
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def text(value, style, lines=2):
    label = Gtk.Label(label=value, xalign=0, wrap=True, lines=lines,
                      wrap_mode=Pango.WrapMode.WORD_CHAR,
                      ellipsize=Pango.EllipsizeMode.END, max_width_chars=35)
    label.add_css_class(style)
    return label


class NotificationCard(Gtk.Box):
    def __init__(self, width, height):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(min(440, max(235, width - 74)), -1)
        scroll.set_max_content_height(min(405, max(100, height - 177)))
        scroll.set_propagate_natural_height(True)
        self.stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        scroll.set_child(self.stack)

        self.clear_button = Gtk.Button(label="  Clear history")
        self.clear_button.connect("clicked", self.confirm_clear)
        self.controls = Gtk.Stack(halign=Gtk.Align.END)
        self.controls.add_named(self.clear_button, "normal")

        confirm = Gtk.Box(spacing=6)
        cancel = Gtk.Button(label="  Cancel")
        cancel.connect("clicked", lambda *_: self.controls.set_visible_child_name("normal"))
        wipe = Gtk.Button(label="  Clear all")
        wipe.add_css_class("window-danger")
        wipe.connect("clicked", self.clear)
        confirm.append(cancel)
        confirm.append(wipe)
        self.controls.add_named(confirm, "confirm")
        self.append(self.controls)
        self.message = text("", "popup-secondary")
        self.message.set_visible(False)
        self.append(self.message)
        self.append(scroll)
        self.snapshot = ()

    def confirm_clear(self, _button):
        self.controls.set_visible_child_name("confirm")
        self.controls.get_visible_child().get_first_child().grab_focus()

    def clear(self, _button):
        try:
            clear_history()
        except (OSError, sqlite3.Error):
            self.message.set_text("Could not clear the notification history.")
            self.message.set_visible(True)
            return
        self.controls.set_visible_child_name("normal")
        self.message.set_visible(False)
        self.refresh()

    def refresh(self):
        try:
            snapshot = saved_notifications()
        except (OSError, ValueError, sqlite3.Error):
            snapshot = None

        if snapshot == self.snapshot:
            return
        self.snapshot = snapshot
        self.clear_button.set_sensitive(bool(snapshot))
        while child := self.stack.get_first_child():
            self.stack.remove(child)
        if snapshot is None:
            self.stack.append(text("Could not read notification history.", "popup-secondary"))
        elif not snapshot:
            self.stack.append(text("No notifications yet.", "popup-secondary"))
        else:
            for entry in snapshot:
                self.stack.append(self.row(entry))

    @staticmethod
    def row(entry):
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        content.append(text(entry.get("app_name") or "Notification", "popup-secondary", 1))
        content.append(text(display_text(entry.get("summary")), "notification-title"))
        body = display_text(entry.get("body"))
        if body:
            content.append(text(body, "popup-secondary", 3))
        row = Gtk.Box(spacing=8)
        row.add_css_class("notification-row")
        sender = app_icon(entry.get("app_name", ""), entry.get("desktop_entry", ""),
                          entry.get("app_icon", ""))
        icon = Gtk.Image.new_from_gicon(sender)
        icon.set_pixel_size(26)
        icon.set_valign(Gtk.Align.START)
        icon.add_css_class("notification-app-icon")
        row.append(icon)

        image = screenshot_path(entry)
        if image:
            try:
                preview = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(image), 120, 72, True)
            except GLib.Error:
                pass
            else:
                picture = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(preview))
                picture.set_halign(Gtk.Align.START)
                content.append(picture)
            actions = Gtk.Box(spacing=6)
            for label, path in (("  Open image", image), ("  Open folder", image.parent)):
                button = Gtk.Button(label=label)
                button.connect("clicked", open_path, path)
                actions.append(button)
            content.append(actions)
        row.append(content)
        return row
