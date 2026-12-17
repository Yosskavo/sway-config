#!/usr/bin/env python3
"""Wayland cards for media and system details, launched from Waybar."""

import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Gtk4LayerShell as Layer, Pango

from listening import active_player, playerctl

MAX_ART_BYTES = 8 * 1024 * 1024
CSS = Path(__file__).with_name("popup.css")


def output(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=1, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def label(text="", css=None, width=None):
    widget = Gtk.Label(label=text, xalign=0)
    if css:
        widget.add_css_class(css)
    if width:
        widget.set_max_width_chars(width)
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    return widget


def box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, children=()):
    widget = Gtk.Box(orientation=orientation, spacing=spacing)
    for child in children:
        widget.append(child)
    return widget


def time_label(value):
    minutes, seconds = divmod(max(0, int(value)), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if minutes >= 60 else f"{minutes}:{seconds:02}"


def monitor_for_popup():
    try:
        outputs = json.loads(output("swaymsg", "-r", "-t", "get_outputs"))
        focused = next((item["name"] for item in outputs if item.get("focused")), None)
    except ValueError:
        return None
    monitors = Gdk.Display.get_default().get_monitors()
    for index in range(monitors.get_n_items()):
        monitor = monitors.get_item(index)
        if monitor.get_connector() == focused:
            return monitor
    return None


def artwork_bytes(uri):
    try:
        address = urlsplit(uri)
        if address.scheme == "file" and address.netloc in {"", "localhost"}:
            path = Path(unquote(address.path))
            if path.is_file() and path.stat().st_size <= MAX_ART_BYTES:
                with path.open("rb") as stream:
                    return stream.read(MAX_ART_BYTES + 1)
        if address.scheme in {"https", "http"}:
            request = Request(uri, headers={"Accept": "image/*"})
            with urlopen(request, timeout=3) as response:
                if urlsplit(response.geturl()).scheme in {"https", "http"}:
                    return response.read(MAX_ART_BYTES + 1)
    except (OSError, ValueError):
        pass
    return b""


class MediaCard(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.uri = ""
        self.closed = False
        self.player = None
        self.art = Gtk.Picture()
        self.art.set_size_request(132, 132)
        self.art.set_content_fit(Gtk.ContentFit.COVER)
        self.placeholder = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        self.placeholder.set_pixel_size(45)
        self.art_stack = Gtk.Overlay()
        self.art_stack.add_css_class("artwork")
        self.art_stack.set_size_request(132, 132)
        self.art_stack.set_valign(Gtk.Align.START)
        self.art_stack.set_overflow(Gtk.Overflow.HIDDEN)
        self.art_stack.set_child(self.placeholder)
        self.art_stack.add_overlay(self.art)
        self.art_stack.set_clip_overlay(self.art, True)
        self.art.set_visible(False)
        self.append(self.art_stack)

        self.title = label("Nothing playing", "popup-track", 27)
        self.artist = label("Artist · —", "popup-secondary", 32)
        self.album = label("Album · —", "popup-album", 32)
        self.progress = Gtk.ProgressBar()
        self.clock = label("Length · 0:00 / —", "popup-time")
        self.clock.set_halign(Gtk.Align.END)

        self.controls = box()
        for text, action in (("⏮", "previous"), ("▶", "play-pause"), ("⏭", "next")):
            button = Gtk.Button(label=text)
            button.set_tooltip_text(action.replace("-", " ").capitalize())
            button.connect("clicked", self.control, action)
            self.controls.append(button)
            if action == "play-pause":
                self.play = button

        details = box(Gtk.Orientation.VERTICAL, 6, (
            self.title, self.artist, self.album, self.progress, self.clock, self.controls,
        ))
        details.set_size_request(205, -1)
        details.set_hexpand(True)
        self.append(details)

    def control(self, _button, action):
        if self.player:
            playerctl("--player", self.player, action)
            self.refresh()

    def load_art(self, uri):
        if self.uri == uri:
            return
        self.uri = uri
        self.art.set_visible(False)
        self.art.set_paintable(None)
        if uri:
            def fetch():
                GLib.idle_add(self.show_art, uri, artwork_bytes(uri))
            threading.Thread(target=fetch, daemon=True).start()

    def show_art(self, uri, data):
        if not self.closed and uri == self.uri and 0 < len(data) <= MAX_ART_BYTES:
            try:
                self.art.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
                self.art.set_visible(True)
            except GLib.Error:
                pass

    def refresh(self):
        selected = active_player()
        self.controls.set_sensitive(selected is not None)
        if selected is None:
            self.player = None
            self.play.remove_css_class("media-playing")
            self.title.set_text("Nothing playing")
            self.artist.set_text("Artist · —")
            self.album.set_text("Album · —")
            self.progress.set_fraction(0)
            self.clock.set_text("Length · 0:00 / —")
            self.load_art("")
            return

        self.player, status = selected
        metadata = playerctl(
            "--player", self.player, "metadata", "--format",
            "{{title}}␟{{artist}}␟{{album}}␟{{mpris:length}}␟{{mpris:artUrl}}",
        )
        metadata = metadata.split("␟", 4)
        title, artist, album, length, art = (metadata + [""] * 5)[:5]
        self.title.set_text(f"Song · {title or self.player}")
        self.artist.set_text(f"Artist · {artist or '—'}")
        self.album.set_text(f"Album · {album or '—'}")
        self.play.set_label("⏸" if status == "Playing" else "▶")
        if status == "Playing":
            self.play.add_css_class("media-playing")
        else:
            self.play.remove_css_class("media-playing")
        duration = int(length) / 1_000_000 if length.isdecimal() else 0
        try:
            position = float(playerctl("--player", self.player, "position") or 0)
        except ValueError:
            position = 0
        if not math.isfinite(position):
            position = 0
        self.progress.set_fraction(min(max(position / duration, 0), 1) if duration else 0)
        self.clock.set_text(f"Length · {time_label(position)} / {time_label(duration) if duration else '—'}")
        self.load_art(art)


def cpu_sample():
    lines = read("/proc/stat").splitlines()
    fields = [int(field) for field in lines[0].split()[1:9]] if lines else [0] * 8
    return sum(fields), sum(fields[3:5])


def gib(value):
    return f"{value / (1024 ** 3):.1f} GiB"


class Metric(Gtk.Box):
    def __init__(self, title):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.add_css_class("metric")
        self.set_hexpand(True)
        row = box()
        name = label(title)
        name.set_hexpand(True)
        self.value = label("—", "metric-value")
        row.append(name)
        row.append(self.value)
        self.append(row)
        self.bar = Gtk.ProgressBar()
        self.append(self.bar)
        self.detail = label("", "popup-secondary", 28)
        self.append(self.detail)

    def update(self, fraction, detail="", value=None):
        self.bar.set_fraction(max(0, min(fraction, 1)) if fraction is not None else 0)
        self.value.set_text(value or (f"{fraction:.0%}" if fraction is not None else "—"))
        self.detail.set_text(detail)


class SystemCard(Gtk.Grid):
    def __init__(self):
        super().__init__(column_spacing=8, row_spacing=8, column_homogeneous=True)
        self.cpu = Metric("  CPU")
        self.memory = Metric("  Memory")
        self.disk = Metric("  Disk")
        self.battery = Metric("  Battery")
        self.volume = Metric("  Volume")
        self.brightness = Metric("  Brightness")
        self.previous_cpu = cpu_sample()
        for index, metric in enumerate((
            self.cpu, self.memory, self.disk, self.battery, self.volume, self.brightness,
        )):
            self.attach(metric, index % 2, index // 2, 1, 1)
        self.set_size_request(360, -1)

    def refresh(self):
        total, idle = cpu_sample()
        old_total, old_idle = self.previous_cpu
        self.previous_cpu = total, idle
        delta = total - old_total
        self.cpu.update(1 - (idle - old_idle) / delta if delta > 0 else None,
                        f"Load {read('/proc/loadavg').partition(' ')[0]}")

        memory = {}
        for line in read("/proc/meminfo").splitlines():
            key, _, value = line.partition(":")
            if key in {"MemAvailable", "MemTotal"}:
                memory[key] = int(value.split()[0]) * 1024
        total = memory.get("MemTotal", 0)
        used = total - memory.get("MemAvailable", total)
        self.memory.update(used / total if total else None, f"{gib(used)} / {gib(total)}")

        disk = shutil.disk_usage(Path.home())
        self.disk.update((disk.total - disk.free) / disk.total, f"{gib(disk.free)} free")

        batteries = []
        for path in Path("/sys/class/power_supply").glob("*"):
            if read(path / "type") == "  Battery" and read(path / "scope") != "Device":
                charge = read(path / "capacity")
                if charge.isdecimal():
                    batteries.append((int(charge), read(path / "status")))
        if batteries:
            self.battery.update(sum(charge for charge, _ in batteries) / (100 * len(batteries)),
                                ", ".join(dict.fromkeys(status for _, status in batteries)))
        else:
            self.battery.update(None, "Unavailable")

        level = output("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@").split()
        if len(level) > 1:
            muted = "[MUTED]" in level
            self.volume.update(float(level[1]), "Muted" if muted else "Speakers")
        else:
            self.volume.update(None, "Unavailable")

        brightness = output("brightnessctl", "-mc", "backlight", "info").split(",")
        level = brightness[3].strip("%") if len(brightness) > 3 else ""
        self.brightness.update(int(level) / 100 if level.isdecimal() else None, "Display backlight")


class Popup(Gtk.ApplicationWindow):
    def __init__(self, application, kind):
        super().__init__(application=application)
        self.kind = kind
        self.add_css_class("panel-popup")
        Layer.init_for_window(self)
        Layer.set_namespace(self, f"waybar-{kind}-card")
        Layer.set_layer(self, Layer.Layer.OVERLAY)
        Layer.set_anchor(self, Layer.Edge.BOTTOM, True)
        Layer.set_margin(self, Layer.Edge.BOTTOM, 10)
        keyboard_mode = (Layer.KeyboardMode.EXCLUSIVE if kind in {"windows", "notifications"}
                         else Layer.KeyboardMode.ON_DEMAND)
        Layer.set_keyboard_mode(self, keyboard_mode)
        monitor = monitor_for_popup()
        if monitor is not None:
            Layer.set_monitor(self, monitor)
        if kind in {"system", "notifications"}:
            Layer.set_anchor(self, Layer.Edge.RIGHT, True)
            Layer.set_margin(self, Layer.Edge.RIGHT, 18)

        if kind == "windows":
            Layer.set_anchor(self, Layer.Edge.LEFT, True)
            Layer.set_margin(self, Layer.Edge.LEFT, 18)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        if kind == "windows":
            from window_cards import WindowCards
            self.detail = WindowCards(self.close, compact=monitor is not None and monitor.get_geometry().width < 640)
            self.set_child(self.detail)
        else:
            headings = {"media": "  Now playing", "system": "  System information",
                        "notifications": "  Notification history"}
            title = label(headings[kind], "popup-heading")
            title.set_hexpand(True)
            close = Gtk.Button(label="×")
            close.set_tooltip_text("Close")
            close.connect("clicked", lambda _button: self.close())
            if kind == "notifications":
                from notification_cards import NotificationCard
                geometry = monitor.get_geometry() if monitor else None
                self.detail = NotificationCard(geometry.width if geometry else 480,
                                               geometry.height if geometry else 600)
            else:
                self.detail = MediaCard() if kind == "media" else SystemCard()
            card = box(Gtk.Orientation.VERTICAL, 10, (box(children=(title, close)), self.detail))
            card.add_css_class("popup-card")
            self.set_child(card)
        self.tick()
        self.timer = GLib.timeout_add(1000, self.tick)
        self.connect("close-request", self.cleanup)

    def tick(self):
        self.detail.refresh()
        return GLib.SOURCE_CONTINUE

    def on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def cleanup(self, _window):
        GLib.source_remove(self.timer)
        if self.kind == "media":
            self.detail.closed = True
        self.get_application().popup = None
        return False


class Application(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.waybar.PanelCards",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.popup = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_path(str(CSS))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def do_command_line(self, command_line):
        arguments = command_line.get_arguments()[1:]
        if len(arguments) != 1 or arguments[0] not in {"media", "system", "windows", "notifications"}:
            print("Usage: panel-popup {media|system|windows|notifications}", file=sys.stderr)
            return 2
        kind = arguments[0]
        if self.popup is not None:
            same = self.popup.kind == kind
            self.popup.close()
            if same:
                return 0
        self.popup = Popup(self, kind)
        self.popup.present()
        return 0


if __name__ == "__main__":
    sys.exit(Application().run(sys.argv))
