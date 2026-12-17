"""Resolve player icons and announce the next track when MPRIS exposes it."""

import fcntl
from html import escape
import math
import os
from pathlib import Path
import subprocess
import sys
import time

from gi.repository import Gio, GLib

from listening import active_player, playerctl

BASE = "org.mpris.MediaPlayer2"
PLAYER = f"{BASE}.Player"
TRACK_LIST = f"{BASE}.TrackList"
OBJECT = "/org/mpris/MediaPlayer2"
ICONS = {"spotify": "spotify-launcher", "chromium": "chromium", "chrome": "google-chrome"}


def mpris(bus, player, interface, method, arguments):
    try:
        response = bus.call_sync(
            f"{BASE}.{player}", OBJECT, interface, method, arguments, None,
            Gio.DBusCallFlags.NO_AUTO_START, 750, None,
        )
    except GLib.Error:
        return None
    return response.unpack()[0]


def prop(bus, player, interface, key):
    return mpris(bus, player, "org.freedesktop.DBus.Properties", "Get",
                 GLib.Variant("(ss)", (interface, key)))


def player_icon(bus, player):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("GioUnix", "2.0")
    from gi.repository import GioUnix, Gtk

    theme = Gtk.IconTheme.new()
    theme.set_theme_name("Adwaita")
    themed = []
    if player:
        family = player.split(".", 1)[0]
        desktop = prop(bus, player, BASE, "DesktopEntry") or family
        for name in dict.fromkeys((desktop, ICONS.get(family, family), family)):
            icon_name = name.removesuffix(".desktop")
            try:
                app = GioUnix.DesktopAppInfo.new(f"{icon_name}.desktop")
            except TypeError:
                # PyGObject raises when the advertised .desktop file is missing.
                app = None
            if app and app.get_icon():
                themed.append(app.get_icon())
            themed.append(Gio.ThemedIcon.new(icon_name))
    for icon in themed:
        paintable = theme.lookup_by_gicon(icon, 24, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags(0))
        file = paintable.get_file()
        path = file.get_path() if file else None
        if path and not Path(path).name.startswith("image-missing"):
            return path
    return str(Path(__file__).with_name("media-fallback.svg"))


def next_track(bus, player, current):
    if prop(bus, player, BASE, "HasTrackList") is not True:
        return None
    if prop(bus, player, PLAYER, "LoopStatus") == "Track" or prop(bus, player, PLAYER, "Shuffle") is True:
        return None
    queue = prop(bus, player, TRACK_LIST, "Tracks")
    if not isinstance(queue, (list, tuple)) or current not in queue:
        return None
    index = queue.index(current) + 1
    if index >= len(queue):
        return None
    metadata = mpris(bus, player, TRACK_LIST, "GetTracksMetadata",
                     GLib.Variant("(ao)", ([queue[index]],)))
    if not metadata or not metadata[0].get("xesam:title"):
        return None
    entry = metadata[0]
    return entry["xesam:title"], ", ".join(entry.get("xesam:artist", []))


def preview(bus, current):
    active = active_player()
    if not active or active[1] != "Playing":
        return current
    player = active[0]
    metadata = prop(bus, player, PLAYER, "Metadata") or {}
    track = metadata.get("mpris:trackid")
    length = metadata.get("mpris:length")
    if not track or not isinstance(length, int) or length <= 10_000_000:
        return None
    key = (player, track)
    try:
        position = float(playerctl("--player", player, "position"))
    except ValueError:
        return current
    remaining = length / 1_000_000 - position
    if not math.isfinite(remaining) or remaining <= 0 or remaining > 10:
        return current if 0 <= remaining <= 12 else None
    if current == key:
        return current
    next_song = next_track(bus, player, track)
    if next_song is None:
        return current
    title, artist = next_song
    body = f"{title} · {artist}" if artist else title
    try:
        subprocess.run(["notify-send", "--app-name=Now Playing", "--urgency=low",
                        "--expire-time=6500", "--icon=audio-x-generic", "Up next", escape(body)],
                       timeout=4, check=True)
    except (OSError, subprocess.SubprocessError):
        return current
    return key


def watch(bus):
    lock = Path(os.environ["XDG_RUNTIME_DIR"]) / "sway-up-next.lock"
    with lock.open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        current = None
        while True:
            current = preview(bus, current)
            time.sleep(1)


if __name__ == "__main__":
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    if sys.argv[1:] == ["icon"]:
        active = active_player()
        icon = player_icon(bus, active[0] if active else None)
        if icon:
            print(icon)
    elif sys.argv[1:] == ["watch"]:
        watch(bus)
    else:
        sys.exit("Usage: media-tools.py {icon|watch}")
