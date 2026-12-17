#!/usr/bin/env python3
"""Size Waybar's per-output layout and refresh it when display geometry changes."""

import copy
import json
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import os

CONFIG = Path(__file__).resolve().parent
CHILD_ENV = os.environ.copy()


def display_widths():
    try:
        result = subprocess.check_output(
            ["swaymsg", "-r", "-t", "get_outputs"], timeout=2, stderr=subprocess.DEVNULL,
        )
        return sorted((item["name"], item["rect"]["width"])
                      for item in json.loads(result) if item["active"])
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def layout(template, name, width):
    bar = copy.deepcopy(template)
    bar["output"] = name
    if width < 1450:
        bar["custom/listening"]["max-length"] = 16
    if width < 1100:
        bar["name"] = "compact"
        bar["margin"] = "0 8 7 8"
        bar["modules-left"].remove("group/tray")
        bar["modules-right"].remove("sway/window")
        bar["clock"]["format"] = "{:%H:%M}"
        bar["custom/listening"]["max-length"] = 10
    if width < 760:
        bar["fixed-center"] = False
        bar["group/media"]["modules"].remove("custom/listening")
    if width < 580:
        bar["modules-left"] = ["custom/windows"]
    if width < 430:
        bar["modules-center"] = []
    return bar


def active_layout(template, displays):
    return [layout(template, name, width) for name, width in displays] if displays else template


def main():
    bar = shutil.which("waybar")
    if not bar:
        bar = str(CONFIG / "runtime/waybar")
        libraries = str(CONFIG / "runtime/lib")
        previous = CHILD_ENV.get("LD_LIBRARY_PATH")
        CHILD_ENV["LD_LIBRARY_PATH"] = f"{libraries}:{previous}" if previous else libraries
    changed = threading.Event()
    stopping = False

    def handle_signal(signum, _frame):
        nonlocal stopping
        stopping = signum in {signal.SIGTERM, signal.SIGINT} or stopping
        changed.set()

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGUSR2):
        signal.signal(signum, handle_signal)

    def desired():
        template = json.loads((CONFIG / "config.jsonc").read_text())
        return active_layout(template, display_widths())

    socket = CHILD_ENV.get("WAYLAND_SOCKET")
    inherited = (int(socket),) if socket is not None else ()
    with tempfile.TemporaryDirectory(prefix="waybar-layout-",
                                     dir=os.environ.get("XDG_RUNTIME_DIR")) as directory:
        config = Path(directory) / "config.json"
        last = desired()
        config.write_text(json.dumps(last))
        with subprocess.Popen([bar, "-c", str(config), "-s", str(CONFIG / "style.css"),
                               *sys.argv[1:]], env=CHILD_ENV, pass_fds=inherited) as process:
            for fd in inherited:
                os.close(fd)
            try:
                while process.poll() is None and not stopping:
                    requested = changed.wait(3)
                    changed.clear()
                    if stopping or process.poll() is not None:
                        break
                    try:
                        current = desired()
                    except (OSError, ValueError) as error:
                        print(f"Waybar configuration: {error}", file=sys.stderr)
                        continue
                    if requested or current != last:
                        pending = config.with_suffix(".tmp")
                        pending.write_text(json.dumps(current))
                        pending.replace(config)
                        process.send_signal(signal.SIGUSR2)
                        last = current
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            return process.returncode


if __name__ == "__main__":
    sys.exit(main())
