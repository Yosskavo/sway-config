#!/usr/bin/env python3
"""Capture Sway outputs or a selected region and copy the PNG."""

from datetime import datetime
from html import escape
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile


def pictures_directory():
    home = Path.home()
    try:
        result = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True,
                                text=True, check=True)
        path = Path(result.stdout.strip())
        if path.is_absolute() and path != home:
            return path
    except (OSError, subprocess.CalledProcessError):
        pass
    return home / "Pictures"


def notify(title, body, urgency="normal"):
    try:
        subprocess.run(["notify-send", "--app-name=Screenshot", "--icon=image-x-generic",
                        f"--urgency={urgency}", title, escape(body)], check=False, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass


def notify_capture(image, copied):
    title = "Screenshot saved and copied" if copied else "Screenshot saved"
    details = image.name
    if not copied:
        details += "\nClipboard copy failed."
    details += "\nClick to open · Right-click for actions"
    try:
        result = subprocess.run([
            "notify-send", "--app-name=Screenshot", f"--icon={image}",
            "--action=default=Open image", "--action=folder=Open folder",
            title, escape(details),
        ], capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired):
        return
    action = result.stdout.strip()
    if action in {"default", "folder"}:
        target = image if action == "default" else image.parent
        try:
            subprocess.Popen(["xdg-open", str(target)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass


def capture_options(mode):
    if mode == "all":
        return []
    if mode == "region":
        selection = subprocess.run(
            ["slurp", "-d", "-F", "MartianMono Nerd Font", "-w", "2",
             "-b", "#1a1b26a8", "-c", "#bb9af7ff", "-s", "#73daca30"],
            capture_output=True, text=True,
        )
        if selection.returncode:
            if selection.stderr.strip() in {"", "selection cancelled"}:
                return None
            raise RuntimeError(selection.stderr.strip() or "Could not select a region.")
        return ["-g", selection.stdout.strip()] if selection.stdout.strip() else None

    result = subprocess.run(["swaymsg", "-r", "-t", "get_outputs"],
                            capture_output=True, text=True, check=True)
    focused = next((output for output in json.loads(result.stdout)
                    if output["active"] and output.get("focused")), None)
    if focused is None:
        raise RuntimeError("Sway reported no focused display.")
    return ["-o", focused["name"]]


def capture_image(mode):
    options = capture_options(mode)
    if options is None:
        return None

    directory = pictures_directory() / "Screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    filename = f"Screenshot-{datetime.now():%Y-%m-%d_%H-%M-%S-%f}.png"
    destination = directory / filename
    with NamedTemporaryFile(dir=directory, prefix=".capture-", suffix=".png", delete=False) as file:
        temporary = Path(file.name)
    try:
        subprocess.run(["grim", *options, str(temporary)], check=True)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)

    try:
        with destination.open("rb") as image:
            subprocess.run(["wl-copy", "--type", "image/png"], stdin=image, check=True)
    except (OSError, subprocess.CalledProcessError):
        return destination, False
    return destination, True


def take_screenshot(mode):
    if mode == "region":
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
        with (runtime / "sway-screenshot-region.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            result = capture_image(mode)
    else:
        result = capture_image(mode)

    # Notification actions can wait for minutes. Let the next capture start now.
    if result is not None:
        notify_capture(*result)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"all", "region", "monitor"}:
        sys.exit("Usage: screenshot.py {all|region|monitor}")
    try:
        take_screenshot(sys.argv[1])
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        notify("Screenshot failed", str(error), "critical")
        print(error, file=sys.stderr)
        sys.exit(1)
