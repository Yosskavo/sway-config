"""An icon grid and contextual actions for Sway windows."""

import importlib.util
from pathlib import Path
import subprocess

import gi
gi.require_version("GioUnix", "2.0")
from gi.repository import Gdk, Gio, GioUnix, Gtk, Pango

settings_path = Path(__file__).resolve().parent.parent / "sway/settings-menu.py"
spec = importlib.util.spec_from_file_location("sway_settings", settings_path)
settings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(settings)


def app_id(node):
    return (node.get("app_id") or (node.get("window_properties") or {}).get("class") or "Window")


def icon_for(node):
    identity = app_id(node)
    for name in dict.fromkeys((identity, identity.casefold())):
        try:
            entry = GioUnix.DesktopAppInfo.new(f"{name.removesuffix('.desktop')}.desktop")
        except TypeError:
            continue
        if entry and entry.get_icon() is not None:
            return entry.get_icon()
    return Gio.ThemedIcon.new_with_default_fallbacks(identity.casefold())


def text(value, style=None):
    label = Gtk.Label(label=value, xalign=0)
    if style:
        label.add_css_class(style)
    return label


def window_title(node):
    return " ".join((node.get("name") or "Untitled").split())


class WindowCards(Gtk.Box):
    def __init__(self, close, compact=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL,
                         spacing=10)
        self.close = close
        self.selected = None
        self.snapshot = None
        self.spaces = []
        self.entries = {}
        self.tiles = {}

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("popup-card")
        header = Gtk.Box(spacing=10)
        title = text("  Open windows", "popup-heading")
        title.set_hexpand(True)
        header.append(title)
        dismiss = Gtk.Button(label="×")
        dismiss.set_tooltip_text("Close")
        dismiss.connect("clicked", lambda *_: close())
        header.append(dismiss)
        card.append(header)
        self.grid = Gtk.Grid(column_spacing=7, row_spacing=7, column_homogeneous=True)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.navigate_grid)
        self.grid.add_controller(keys)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(346, -1)
        scroll.set_propagate_natural_height(True)
        scroll.set_max_content_height(305)
        scroll.set_child(self.grid)
        card.append(scroll)
        self.append(card)

        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.side.add_css_class("popup-card")
        self.side.add_css_class("window-actions")
        self.side.set_size_request(212, -1)
        self.side.set_valign(Gtk.Align.START)
        self.name = text("", "popup-heading")
        self.name.set_max_width_chars(20)
        self.name.set_ellipsize(Pango.EllipsizeMode.END)
        self.side.append(self.name)
        self.detail = text("", "popup-secondary")
        self.detail.set_wrap(True)
        self.detail.set_max_width_chars(23)
        self.side.append(self.detail)
        self.side.append(self.button("  Go to window", self.go))
        self.side.append(self.button("  Bring here", self.bring))
        self.minimize_button = self.button("  Minimize window", self.minimize)
        self.side.append(self.minimize_button)
        self.fullscreen_button = self.button("  Fullscreen", self.fullscreen)
        self.side.append(self.fullscreen_button)
        self.destinations = Gtk.StringList.new([])
        self.destination = Gtk.DropDown(model=self.destinations)
        self.destination.set_tooltip_text("Destination workspace")
        self.side.append(self.destination)
        self.move_button = self.button("  Move to workspace", self.move)
        self.side.append(self.move_button)
        close_button = self.button("  Close window", self.close_window)
        close_button.add_css_class("window-danger")
        self.side.append(close_button)
        self.feedback = text("", "popup-secondary")
        self.feedback.set_wrap(True)
        self.feedback.set_max_width_chars(23)
        self.side.append(self.feedback)
        self.side.set_visible(False)
        self.append(self.side)

    @staticmethod
    def button(title, action):
        button = Gtk.Button(label=title)
        button.connect("clicked", lambda *_: action())
        return button

    def refresh(self):
        try:
            self.spaces, windows = settings.window_layout()
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            return
        self.entries = {node["id"]: (place, node, floating) for place, node, floating in windows}
        snapshot = [(place, node["id"], app_id(node), node.get("name")) for place, node, _ in windows]
        if snapshot == self.snapshot:
            return
        first_refresh = self.snapshot is None
        self.snapshot = snapshot
        focused = self.get_root().get_focus()
        focused_id = next((key for key, tile in self.tiles.items() if tile is focused), None)
        self.tiles.clear()
        while child := self.grid.get_first_child():
            self.grid.remove(child)
        if not windows:
            self.grid.attach(text("No open windows"), 0, 0, 4, 1)
        display = self.get_display()
        theme = Gtk.IconTheme.get_for_display(display)
        for i, (place, node, _) in enumerate(windows):
            identifier = node["id"]
            icon = icon_for(node)
            if not theme.has_gicon(icon):
                icon = Gio.ThemedIcon.new("application-x-executable")
            image = Gtk.Image.new_from_gicon(icon)
            image.set_pixel_size(31)
            caption = text(app_id(node))
            caption.set_xalign(.5)
            caption.set_max_width_chars(8)
            caption.set_ellipsize(Pango.EllipsizeMode.END)
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            content.append(image)
            content.append(caption)
            button = Gtk.Button(child=content)
            button.add_css_class("window-tile")
            if identifier == self.selected:
                button.add_css_class("selected-tile")
            button.set_tooltip_text(f"{window_title(node)} · {place}")
            button.connect("clicked", lambda button, key=identifier: self.select(key, button))
            self.grid.attach(button, i % 4, i // 4, 1, 1)
            self.tiles[identifier] = button
        if self.tiles and (first_refresh or focused_id is not None):
            tile = self.tiles.get(focused_id) or next(iter(self.tiles.values()))
            tile.grab_focus()
        if self.selected not in self.entries:
            self.selected = None
            self.side.set_visible(False)
        elif self.selected is not None:
            self.update_side()

    def navigate_grid(self, _controller, key, _code, modifiers):
        steps = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
                 Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if key not in steps or modifiers & (Gdk.ModifierType.CONTROL_MASK |
                                             Gdk.ModifierType.ALT_MASK |
                                             Gdk.ModifierType.SUPER_MASK):
            return False
        tiles = list(self.tiles.values())
        focused = self.get_root().get_focus()
        if focused not in tiles:
            return False
        row, column = divmod(tiles.index(focused), 4)
        dx, dy = steps[key]
        next_column = column + dx
        destination = (row + dy) * 4 + next_column
        if 0 <= next_column < 4 and 0 <= destination < len(tiles):
            tiles[destination].grab_focus()
        return True

    def select(self, identifier, button):
        self.selected = identifier
        child = self.grid.get_first_child()
        while child:
            child.remove_css_class("selected-tile")
            child = child.get_next_sibling()
        button.add_css_class("selected-tile")
        self.feedback.set_text("")
        self.update_side()
        self.side.set_visible(True)

    def update_side(self):
        place, node, _ = self.entries[self.selected]
        self.name.set_text(app_id(node))
        place_label = "Scratchpad" if place == "__i3_scratch" else f"Workspace {place}"
        self.detail.set_text(f"{window_title(node)}\n{place_label}")
        self.minimize_button.set_label("  Restore window" if place == "__i3_scratch" else "  Minimize window")
        self.fullscreen_button.set_label("  Exit fullscreen" if node.get("fullscreen_mode") else "  Fullscreen")
        self.fullscreen_button.set_sensitive(place != "__i3_scratch")
        names = dict.fromkeys(str(n) for n in range(1, 11))
        names.update(dict.fromkeys(space["name"] for space in self.spaces if not space["name"].startswith("__")))
        names.pop(place, None)
        if list(names) != [self.destinations.get_string(i) for i in range(self.destinations.get_n_items())]:
            self.destinations.splice(0, self.destinations.get_n_items(), list(names))

    def do_action(self, action):
        try:
            self.refresh()
            if self.selected not in self.entries:
                return
            action(*self.entries[self.selected])
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            self.feedback.set_text(str(error))

    def go(self):
        def action(place, node, _floating):
            match = f'[con_id={node["id"]}]'
            if place == "__i3_scratch":
                settings.sway("command", f"{match} scratchpad show")
            settings.sway("command", f"{match} focus")
            self.close()
        self.do_action(action)

    def transfer(self, destination):
        def action(place, node, floating):
            if destination and destination != place:
                error = []
                settings.move_window(node, floating, destination, self.spaces, report=error.append)
                self.feedback.set_text(error[0] if error else f"Moved to workspace {destination}.")
                self.refresh()
            elif destination:
                self.feedback.set_text("This window is already here.")
        self.do_action(action)

    def bring(self):
        try:
            current = next((w["name"] for w in settings.sway("get_workspaces") if w["focused"]), None)
            self.transfer(current)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            self.feedback.set_text(str(error))

    def move(self):
        destination = self.destination.get_selected_item()
        if destination:
            self.transfer(destination.get_string())

    def minimize(self):
        def action(place, node, _floating):
            if place == "__i3_scratch":
                self.go()
            else:
                settings.sway("command", f'[con_id={node["id"]}] move scratchpad')
                self.close()
        self.do_action(action)

    def fullscreen(self):
        def action(place, node, _floating):
            if place != "__i3_scratch":
                match = f'[con_id={node["id"]}]'
                settings.sway("command", f"{match} focus; {match} fullscreen toggle")
                self.close()
        self.do_action(action)

    def close_window(self):
        def action(_place, node, _floating):
            settings.sway("command", f'[con_id={node["id"]}] kill')
            self.refresh()
        self.do_action(action)
