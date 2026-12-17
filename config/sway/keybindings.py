#!/usr/bin/env python3
"""Display a searchable guide to bindings declared by the Sway config."""

import glob
import os
from pathlib import Path
import re
import shlex
import subprocess

CONFIG = Path(__file__).resolve().with_name("config")
MODIFIERS = {
    "Mod4": "Super", "Mod1": "Alt", "Control": "Ctrl", "question": "?",
    "Return": "Enter", "Escape": "Esc", "space": "Space", "minus": "−", "comma": ",",
    "slash": "/", "XF86AudioMute": "Speaker mute", "XF86AudioMicMute": "Mic mute",
    "XF86AudioLowerVolume": "Volume down", "XF86AudioRaiseVolume": "Volume up",
    "XF86AudioPlay": "Play", "XF86AudioPause": "Pause", "XF86AudioPrev": "Previous track",
    "XF86AudioNext": "Next track", "XF86AudioStop": "Stop",
    "XF86MonBrightnessDown": "Brightness down", "XF86MonBrightnessUp": "Brightness up",
}
ACTIONS = {
    "kill": "Close focused window", "reload": "Reload Sway", "splith": "Split horizontally",
    "splitv": "Split vertically", "layout stacking": "Stack windows",
    "layout tabbed": "Use tabs", "layout toggle split": "Switch split direction",
    "fullscreen": "Toggle fullscreen", "floating toggle": "Toggle floating window",
    "focus mode_toggle": "Switch focus between tiled and floating windows",
    "focus parent": "Focus parent container", "move scratchpad": "Send window to scratchpad",
    "scratchpad show": "Show or hide scratchpad", 'mode "resize"': "Enter resize mode",
    'mode "default"': "Leave resize mode", "exec kitty": "Open Kitty",
    "exec rofi -show drun": "Open application launcher", "exec swaylock -f": "Lock the screen",
}
EXECUTABLES = {
    "file-manager": "Open Yazi",
    "workspace-grid.py": "Toggle sticky window",
    "settings-menu.py": "Open desktop settings", "keybindings.py": "Show keyboard shortcuts",
    "sign-out": "Open the session and power menu",
}
HARDWARE = {
    "XF86AudioMute": "Toggle speaker mute", "XF86AudioMicMute": "Toggle microphone mute",
    "XF86AudioLowerVolume": "Lower volume", "XF86AudioRaiseVolume": "Raise volume",
    "XF86AudioPlay": "Play or pause", "XF86AudioPause": "Play or pause",
    "XF86AudioPrev": "Play previous track", "XF86AudioNext": "Play next track",
    "XF86AudioStop": "Stop playback", "XF86MonBrightnessDown": "Lower screen brightness",
    "XF86MonBrightnessUp": "Raise screen brightness",
}


def description(command, key):
    if key in HARDWARE:
        return HARDWARE[key]
    if command in ACTIONS:
        return ACTIONS[command]
    for prefix, text in (
        ("move container to workspace number ", "Move window to workspace "),
        ("workspace number ", "Switch to workspace "),
        ("focus ", "Focus "), ("move ", "Move window "), ("resize ", "Resize: "),
    ):
        if command.startswith(prefix):
            return text + command[len(prefix):]
    if command.startswith("exec "):
        words = shlex.split(command)
        if len(words) > 1:
            executable = Path(words[1]).name
            if executable == "screenshot.py":
                return {
                    "all": "Capture all displays", "region": "Capture a region",
                    "monitor": "Capture the focused display",
                }.get(words[-1], "Take a screenshot")
            if executable == "settings-menu.py" and words[-1] == "windows":
                return "Manage open windows"
            if executable == "lock-screen":
                return "Lock the screen and pause media"
            if executable in EXECUTABLES:
                return EXECUTABLES[executable]
    return command


def parse_config(path, variables, visited, bindings):
    path = path.resolve()
    if path in visited or not path.is_file():
        return
    visited.add(path)
    scope = ""
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("set "):
            _, name, value = line.split(maxsplit=2)
            variables[name] = value
            continue
        line = re.sub(r"\$[a-zA-Z0-9_-]+", lambda m: variables.get(m[0], m[0]), line)
        if line.startswith("include "):
            for pattern in shlex.split(line.removeprefix("include ")):
                candidate = Path(os.path.expanduser(os.path.expandvars(pattern)))
                for file in sorted(glob.glob(str(path.parent / candidate))):
                    parse_config(Path(file), variables, visited, bindings)
            continue
        mode = re.fullmatch(r'mode\s+"?([^" {]+)"?\s*\{', line)
        if mode:
            scope = mode[1].capitalize()
            continue
        if line == "}":
            scope = ""
            continue
        match = re.match(r"bind(?:sym|code)\s+(?:--\S+\s+)*(\S+)\s+(.+)", line)
        if match:
            combo, command = match.groups()
            keys = combo.split("+")
            title = " + ".join(MODIFIERS.get(key, key.upper() if len(key) == 1 else key)
                               for key in keys)
            bindings[(scope, title)] = description(command, keys[-1])
        if line.startswith("floating_modifier "):
            mod = line.split()[1]
            bindings[("", f"{MODIFIERS.get(mod, mod)} + Left drag")] = "Move window with the mouse"
            bindings[("", f"{MODIFIERS.get(mod, mod)} + Right drag")] = "Resize window with the mouse"


def rows(path):
    bindings = {}
    parse_config(path, {}, set(), bindings)
    return [f"  {scope + ' · ' if scope else ''}{combo}    —    {action}"
            for (scope, combo), action in bindings.items()]


if __name__ == "__main__":
    subprocess.run(
        ["rofi", "-dmenu", "-p", "  Keyboard shortcuts", "-no-custom", "-no-show-icons",
         "-theme-str", "window { width: 51em; } listview { lines: 12; }",
         "-mesg", "Search by shortcut or action. Esc closes this guide."],
        input="\n".join(rows(CONFIG)) + "\n", text=True, stdout=subprocess.DEVNULL,
        check=False,
    )
