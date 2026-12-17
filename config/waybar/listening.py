#!/usr/bin/env python3
"""Show and control the most relevant MPRIS player in Waybar."""

from html import escape
import json
import subprocess
import sys


def playerctl(*args):
    try:
        result = subprocess.run(["playerctl", *args], capture_output=True, text=True, timeout=1)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def active_player():
    paused = None
    for player in playerctl("--list-all").splitlines():
        status = playerctl("--player", player, "status")
        if status == "Playing":
            return player, status
        if status == "Paused" and paused is None:
            paused = player, status
    return paused


def main():
    action = sys.argv[1] if len(sys.argv) == 2 else None
    selected = active_player()
    if action in {"play-pause", "previous", "next"}:
        if selected:
            playerctl("--player", selected[0], action)
        return
    if selected is None:
        print(json.dumps({"text": "Nothing playing", "tooltip": "No active media player",
                          "class": "idle"}))
        return

    player, status = selected
    title = playerctl("--player", player, "metadata", "--format", "{{title}}")
    artist = playerctl("--player", player, "metadata", "--format", "{{artist}}")
    text = " · ".join(part for part in (title or player, artist) if part)
    print(json.dumps({"text": escape(" ".join(text.split())),
                      "tooltip": escape(f"{status} · {player}\n{text}"),
                      "class": status.lower()}))


if __name__ == "__main__":
    main()
