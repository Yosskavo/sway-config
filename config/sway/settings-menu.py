#!/usr/bin/env python3
"""Open the Rofi menu for Sway desktop and lock-screen settings."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CONFIG = Path(__file__).resolve().parent
SAVED = CONFIG / "settings-menu.conf"
WALLPAPERS = Path.home() / ".wallpaper"
AVATAR = WALLPAPERS / ".face"
TERMINAL_CONFIG = CONFIG.parent / "kitty" / "terminal-background.conf"
IMAGE_TYPES = {".png", ".jpg", ".jpeg"}
CONFIRM_SECONDS = 15
LOCK_CONFIG = CONFIG.parent / "swaylock" / "config"
LOCK_MARKER = "# Settings menu lock wallpaper"
LOCK_END = "# End settings menu lock wallpaper"
DEFAULT_WALLPAPER = "output * bg #1a1b26 solid_color"


MENU_ICONS = {'Wallpaper': '\uf03e', 'Display': '\uf108', 'Lock screen wallpaper': '\uf023', 'Lock screen profile picture': '\uf007', 'Wi-Fi': '\uf1eb', 'Bluetooth': '\uf294', 'Open windows': '\uf009', 'Choose image': '\uf03e', 'Use default avatar': '\uf007', 'Use solid color': '\uf108', 'Original': '\uf03e', 'Blurred': '\uf185', 'Position': '\uf047', 'Back': '\uf060', 'Resolution and refresh rate': '\uf108', 'Scale': '\uf065', 'Orientation': '\uf021', 'Revert': '\uf060', 'Keep': '\uf00c'}


def menu(prompt, rows, message="", timeout=None, icons=False, editable=False):
    title = MENU_ICONS.get(prompt, "")
    if not icons and not editable:
        rows = [f"{MENU_ICONS[row]}  {row}" if row in MENU_ICONS else row for row in rows]
    args = ["rofi", "-dmenu", "-p", f"{title}  {prompt}", "-format", "s" if editable else "i"]
    if not editable:
        args.append("-no-custom")
    if message:
        args.extend(["-mesg", message])
    if icons:
        args.append("-show-icons")
    try:
        result = subprocess.run(
            args, input="\n".join(rows) + "\n", text=True,
            capture_output=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None
    if result.returncode == 1:
        return None
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Rofi could not open the menu.")
    response = result.stdout.strip()
    return response if editable else int(response)


def alert(message):
    subprocess.run(["rofi", "-e", message], check=False)


def sway(kind, command=None):
    args = ["swaymsg", "-r", "-t", kind]
    if command is not None:
        args.extend(["--", command])
    result = subprocess.run(args, capture_output=True, text=True, timeout=4)
    if result.returncode and not result.stdout.strip():
        raise RuntimeError(result.stderr.strip() or "Could not reach the Sway session.")
    response = json.loads(result.stdout)
    if command is not None:
        for reply in response:
            if not reply.get("success"):
                raise RuntimeError(reply.get("error") or "Sway rejected the setting.")
    return response


def read_settings():
    return SAVED.read_text().splitlines()


def save_setting(lines, command):
    key = command.split(maxsplit=3)[:3]
    updated = [line for line in lines if line.split(maxsplit=3)[:3] != key]
    updated.append(command)
    with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG, delete=False) as file:
        path = Path(file.name)
        try:
            file.write("\n".join(updated) + "\n")
            file.close()
            path.replace(SAVED)
        finally:
            path.unlink(missing_ok=True)


def display_name(path):
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(path.relative_to(WALLPAPERS)))


def pick_image(prompt):
    images = sorted(
        (path for path in WALLPAPERS.rglob("*")
         if path.suffix.lower() in IMAGE_TYPES and path.is_file()
         and not any(part.startswith(".") for part in path.relative_to(WALLPAPERS).parts)),
        key=lambda path: display_name(path).casefold(),
    )
    if not images:
        alert(f"Add PNG or JPEG images to {WALLPAPERS}, then reopen this picker.")
        return
    rows = [f"{display_name(path)}\0icon\x1f{path}"
            if not re.search(r"[\x00-\x1f\x7f]", str(path)) else display_name(path)
            for path in images]
    choice = menu(prompt, rows, "PNG and JPEG images from ~/.wallpaper", icons=True)
    if choice is None:
        return None
    image = images[choice]
    if not image.is_file():
        raise RuntimeError("That image has been moved or deleted.")
    return image


def choose_wallpaper():
    image = pick_image("Wallpaper")
    if image is None:
        return
    lines = read_settings()
    digest = hashlib.sha256(os.fsencode(image)).hexdigest()
    link = WALLPAPERS / f".wallpaper-{digest}{image.suffix.lower()}"
    new_link = not link.is_symlink()
    if new_link:
        link.symlink_to(image)

    previous = next((line for line in lines if line.startswith("output * bg ")),
                    DEFAULT_WALLPAPER)
    command = f"output * bg \"{link}\" fill"
    try:
        sway("command", command)
        try:
            save_setting(lines, command)
        except OSError:
            sway("command", previous)
            raise
    except Exception:
        if new_link:
            link.unlink(missing_ok=True)
        raise

    old_path = re.fullmatch(r'output \* bg "([^"]+)" fill', previous)
    if old_path:
        old_link = Path(old_path[1])
        managed = old_link.parent == WALLPAPERS and old_link.name.startswith(".wallpaper-")
        if old_link != link and managed and old_link.is_symlink():
            old_link.unlink(missing_ok=True)

    if TERMINAL_CONFIG.is_file():
        refresh_terminal_background(image)


def prepare_image(image, prefix, description, video_filter=None):
    with tempfile.NamedTemporaryFile(
        dir=WALLPAPERS, prefix=prefix, suffix=".png", delete=False,
    ) as file:
        prepared = Path(file.name)
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
               "-i", str(image), "-frames:v", "1"]
    if video_filter:
        command.extend(["-vf", video_filter])
    command.extend(["-c:v", "png", "-threads", "1", str(prepared)])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=45)
        if result.returncode or not prepared.stat().st_size:
            raise RuntimeError(f"Could not prepare {description}.")
    except Exception:
        prepared.unlink(missing_ok=True)
        raise
    return prepared


def refresh_terminal_background(image):
    previous = TERMINAL_CONFIG.read_text().strip() if TERMINAL_CONFIG.exists() else ""
    previous_image = Path(previous.removeprefix("background_image "))
    prepared = prepare_image(
        image, ".terminal-wallpaper-", "the terminal background",
        "scale=w='min(1600,iw)':h='min(1000,ih)':"
        "force_original_aspect_ratio=decrease,gblur=sigma=25:steps=2",
    )
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=TERMINAL_CONFIG.parent, delete=False,
        ) as file:
            config = Path(file.name)
            try:
                file.write(f"background_image {prepared}\n")
                file.close()
                config.replace(TERMINAL_CONFIG)
            finally:
                config.unlink(missing_ok=True)
    except Exception:
        prepared.unlink(missing_ok=True)
        raise
    if (previous_image.parent == WALLPAPERS
            and re.fullmatch(r"\.terminal-wallpaper-[\w-]+\.png", previous_image.name)):
        previous_image.unlink(missing_ok=True)


def avatar_settings():
    prompt = "Lock screen profile picture"
    choice = menu(prompt, ["Choose image", "Use default avatar"])
    if choice is None:
        return
    if choice == 1:
        AVATAR.unlink(missing_ok=True)
        return
    image = pick_image(prompt)
    if image is None:
        return
    prepared = prepare_image(
        image, ".face-", "the profile picture",
        "crop=min(iw\\,ih):min(iw\\,ih),scale=256:256:flags=lanczos",
    )
    try:
        prepared.replace(AVATAR)
    finally:
        prepared.unlink(missing_ok=True)


def apply_lock_wallpaper(image, blur=False):
    previous = LOCK_CONFIG.read_text()
    block = re.compile(
        rf"(?ms)^{re.escape(LOCK_MARKER)}\n.*?^{re.escape(LOCK_END)}\n?",
    )
    match = block.search(previous)
    previous_image = None
    if match:
        saved_image = next((line.removeprefix("image=") for line in match[0].splitlines()
                            if line.startswith("image=")), None)
        if saved_image:
            previous_image = Path(saved_image)
    base = block.sub("", previous).rstrip()
    directory = LOCK_CONFIG.parent
    generated = None
    try:
        if image is not None:
            video_filter = None
            if blur:
                video_filter = ("scale=w='min(3840,iw)':h='min(2160,ih)':"
                                "force_original_aspect_ratio=decrease,gblur=sigma=26:steps=2")
            generated = prepare_image(image, ".lock-wallpaper-", "the lock-screen wallpaper",
                                      video_filter)
        directive = f"image={generated}\nscaling=fill" if generated else "scaling=solid_color"
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as file:
            config = Path(file.name)
            try:
                os.fchmod(file.fileno(), LOCK_CONFIG.stat().st_mode & 0o777)
                file.write(f"{base}\n\n{LOCK_MARKER}\n{directive}\n{LOCK_END}\n")
                file.close()
                config.replace(LOCK_CONFIG)
            finally:
                config.unlink(missing_ok=True)
    except Exception:
        if generated is not None:
            generated.unlink(missing_ok=True)
        raise
    if (previous_image is not None and previous_image.parent == WALLPAPERS
            and re.fullmatch(r"\.lock-wallpaper-[\w-]+\.png", previous_image.name)):
        previous_image.unlink(missing_ok=True)


def lock_wallpaper_settings():
    choice = menu("Lock screen wallpaper", ["Choose image", "Use solid color"])
    if choice is None:
        return
    if choice == 1:
        apply_lock_wallpaper(None)
        return
    image = pick_image("Lock screen wallpaper")
    if image is None:
        return
    style = menu("Lock screen wallpaper", ["Original", "Blurred"],
                 "Blurred images are prepared before the lock screen uses them.")
    if style is not None:
        apply_lock_wallpaper(image, blur=style == 1)


def mode_value(mode):
    return mode["width"], mode["height"], mode["refresh"]


def mode_label(mode):
    width, height, refresh = mode
    return f"{width} × {height}   {refresh / 1000:g} Hz"


def position(output):
    return output["rect"]["x"], output["rect"]["y"]


def display_choice(output, setting):
    if setting == "mode":
        current = mode_value(output["current_mode"])
        choices = sorted({mode_value(mode) for mode in output["modes"]} | {current},
                         reverse=True)
        labels = [mode_label(mode) for mode in choices]
        prompt = "Resolution and refresh rate"
    elif setting == "scale":
        current = output["scale"]
        choices = sorted({1, 1.25, 1.5, 1.75, 2, 2.5, 3, current})
        labels = [f"{round(scale * 100)}%" for scale in choices]
        prompt = "Scale"
    elif setting == "transform":
        current = output["transform"]
        orientations = {
            "normal": "Landscape", "90": "Rotate 90°", "180": "Rotate 180°",
            "270": "Rotate 270°", "flipped": "Mirror",
            "flipped-90": "Mirror and rotate 90°", "flipped-180": "Mirror and rotate 180°",
            "flipped-270": "Mirror and rotate 270°",
        }
        choices = list(orientations)
        labels = list(orientations.values())
        prompt = "Orientation"
    else:
        current = position(output)
        answer = menu("Position", [], f"Enter X Y in logical pixels. Current: {current[0]} {current[1]}",
                      editable=True)
        if not answer:
            return current, current
        if not re.fullmatch(r"-?[0-9]{1,5}\s+-?[0-9]{1,5}", answer):
            raise RuntimeError("Enter two whole numbers separated by a space, such as 1920 0.")
        return current, tuple(map(int, answer.split()))

    rows = [f"{label}  (current)" if value == current else label
            for label, value in zip(labels, choices)]
    choice = menu(prompt, rows)
    return current, current if choice is None else choices[choice]


def output_command(name, setting, value):
    if setting == "mode":
        width, height, refresh = value
        value = f"{width}x{height}@{refresh / 1000:.3f}Hz" if refresh else f"{width}x{height}"
    elif setting == "pos":
        value = f"{value[0]} {value[1]}"
    return f'output "{name}" {setting} {value}'


def current_value(output, setting):
    if setting == "mode":
        return mode_value(output["current_mode"])
    if setting == "pos":
        return position(output)
    return output[setting]


def preview_display(output, setting, old, new):
    name = output["name"]
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]+", name):
        raise RuntimeError(f"Unsupported display name: {name}")
    command = output_command(name, setting, new)
    rollback = output_command(name, setting, old)
    lines = read_settings()
    saved = False
    try:
        sway("command", command)
        actual = next((item for item in sway("get_outputs") if item["name"] == name), None)
        if actual is None or current_value(actual, setting) != new:
            raise RuntimeError("The display did not apply that setting.")
        if menu("Keep display change?", ["Revert", "Keep"],
                f"Reverts automatically in {CONFIRM_SECONDS} seconds.",
                timeout=CONFIRM_SECONDS) == 1:
            save_setting(lines, command)
            saved = True
    finally:
        if not saved:
            sway("command", rollback)


def display_settings():
    while True:
        outputs = [output for output in sway("get_outputs") if output["active"]]
        if not outputs:
            alert("Sway reported no active displays.")
            return
        labels = [f'{output["name"]}   {mode_label(mode_value(output["current_mode"]))}'
                  for output in outputs]
        choice = menu("Display", labels + ["Back"])
        if choice is None or choice == len(outputs):
            return
        name = outputs[choice]["name"]
        while True:
            output = next((item for item in sway("get_outputs")
                           if item["name"] == name and item["active"]), None)
            if output is None:
                return
            choice = menu(name, ["Resolution and refresh rate", "Scale", "Orientation",
                                 "Position", "Back"])
            if choice is None or choice == 4:
                break
            setting = ("mode", "scale", "transform", "pos")[choice]
            try:
                old, new = display_choice(output, setting)
                if old != new:
                    preview_display(output, setting, old, new)
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                alert(str(error))


def connectivity(kind):
    commands = {"wifi": ("Wi-Fi", "impala", "iwd"), "bluetooth": ("Bluetooth", "bluetui", "bluetooth")}
    title, program, service = commands[kind]
    active = subprocess.run(["systemctl", "is-active", "--quiet", f"{service}.service"], timeout=4)
    if active.returncode:
        alert(f"{title} service is inactive. Start it with sudo systemctl enable --now {service}.service.")
        return
    subprocess.Popen(["kitty", "--title", title, program], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def workspace_windows(node, floating=False):
    if node.get("pid") and node["type"] in {"con", "floating_con"}:
        yield node, floating
    for child in node["nodes"]:
        yield from workspace_windows(child, floating)
    for child in node["floating_nodes"]:
        yield from workspace_windows(child, True)


def window_layout():
    spaces = [node for output in sway("get_tree")["nodes"]
              for node in output["nodes"] if node["type"] == "workspace"
              and not node["name"].startswith("__sway_grid_staging_")]
    windows = [(space["name"], node, floating) for space in spaces
               for node, floating in workspace_windows(space)]
    return spaces, windows


def move_window(node, floating, destination, spaces, report=alert):
    workspace = next((space for space in spaces if space["name"] == destination), None)
    if not floating and workspace is not None:
        occupied = [view for view, floating in workspace_windows(workspace) if not floating]
        if any(view["id"] == node["id"] for view in occupied):
            return
        if len(occupied) >= 4:
            report("That workspace already has four tiled windows. Choose one with space.")
            return
    sway("command", f'[con_id={node["id"]}] move container to workspace {json.dumps(destination, ensure_ascii=False)}')


def window_manager():
    subprocess.Popen([str(CONFIG.parent / "waybar/panel-popup"), "windows"],
                     stdin=subprocess.DEVNULL, start_new_session=True)


def main():
    with (CONFIG / ".settings-menu.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while True:
            choice = menu("Settings", [
                "Wallpaper", "Display", "Lock screen wallpaper", "Lock screen profile picture",
                "Wi-Fi", "Bluetooth", "Open windows",
            ])
            if choice is None:
                return
            try:
                if choice == 0:
                    choose_wallpaper()
                elif choice == 1:
                    display_settings()
                elif choice == 2:
                    lock_wallpaper_settings()
                elif choice == 3:
                    avatar_settings()
                elif choice in {4, 5}:
                    connectivity("wifi" if choice == 4 else "bluetooth")
                    return
                else:
                    window_manager()
                    return
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                alert(str(error))


if __name__ == "__main__":
    try:
        action = sys.argv[1:]
        if action == ["windows"]:
            window_manager()
        elif len(action) == 1 and action[0] in {"wifi", "bluetooth"}:
            connectivity(action[0])
        else:
            main()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        alert(str(error))
        print(error, file=sys.stderr)
        sys.exit(1)
