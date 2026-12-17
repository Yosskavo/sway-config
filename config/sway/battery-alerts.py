#!/usr/bin/env python3
"""Notify once at each low-battery threshold while discharging."""

import fcntl
import os
from pathlib import Path
import subprocess
import time

POWER_SUPPLIES = Path("/sys/class/power_supply")
WARNINGS = {
    20: ("low", "battery-low", "Battery low"),
    10: ("normal", "battery-caution", "Battery very low"),
    5: ("critical", "battery-empty", "Battery critical"),
}


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def battery_state():
    batteries = []
    for device in POWER_SUPPLIES.iterdir():
        if (read(device / "type") != "Battery" or read(device / "present") == "0"
                or read(device / "scope") == "Device"):
            continue
        capacity = read(device / "capacity")
        if capacity.isdecimal():
            batteries.append((device, int(capacity)))
    if not batteries:
        return None

    energy = [(read(device / "energy_now"), read(device / "energy_full"))
              for device, _ in batteries]
    if len(batteries) == 1:
        remaining = batteries[0][1]
    elif all(now.isdecimal() and full.isdecimal() and int(full) > 0 for now, full in energy):
        remaining = 100 * sum(int(now) for now, _ in energy) // sum(int(full) for _, full in energy)
    else:
        remaining = sum(capacity for _, capacity in batteries) // len(batteries)
    discharging = any(read(device / "status") == "Discharging" for device, _ in batteries)
    return min(remaining, 100), discharging


def due_warnings(remaining, discharging, announced):
    # Ignore small fluctuations during discharge. A recharge can re-arm a threshold.
    margin = 2 if discharging else 0
    announced.intersection_update(
        threshold for threshold in WARNINGS if remaining <= threshold + margin
    )
    if not discharging:
        return []
    return [threshold for threshold in WARNINGS
            if remaining <= threshold and threshold not in announced]


def notify(threshold, remaining):
    urgency, icon, title = WARNINGS[threshold]
    try:
        subprocess.run(
            ["notify-send", "--app-name=Battery", "--urgency=" + urgency,
             "--icon=" + icon, title, f"{remaining}% remaining. Connect your charger."],
            check=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def main():
    lock_path = Path(os.environ["XDG_RUNTIME_DIR"]) / "sway-battery-alerts.lock"
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return

        announced = set()
        while True:
            state = battery_state()
            if state is not None:
                remaining, discharging = state
                due = due_warnings(remaining, discharging, announced)
                # After sleep, warn once at the most urgent threshold crossed.
                if due and notify(min(due), remaining):
                    announced.update(due)
            time.sleep(15)


if __name__ == "__main__":
    main()
