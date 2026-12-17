#!/usr/bin/env python3
"""Keep ordinary tiled windows in a two-column Sway grid."""

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

LIMIT = 4
STAGE = f"__sway_grid_staging_{os.getpid()}"
STICKY_MARK = "__sway_grid_sticky_from_tile"
CHANGES = {"new", "close", "move", "floating", "fullscreen_mode"}


def sway(kind, message=None):
    args = ["swaymsg", "-r", "-t", kind]
    if message is not None:
        args.extend(["--", message])
    result = subprocess.run(args, capture_output=True, text=True, timeout=6)
    if result.returncode and not result.stdout:
        raise RuntimeError(result.stderr.strip() or "Could not reach Sway")
    return json.loads(result.stdout)


def run(commands):
    if not commands:
        return
    result = sway("command", "; ".join(commands))
    errors = [reply.get("error", "Sway rejected a window change") for reply in result
              if not reply.get("success")]
    if errors:
        raise RuntimeError("; ".join(errors))


def selector(node_id):
    return f"[con_id={int(node_id)}]"


def quote(name):
    return json.dumps(name, ensure_ascii=False)


def target(name):
    return f"workspace --no-auto-back-and-forth {quote(name)}"


def on_screen(tree):
    return [(output["name"], workspace)
            for output in tree["nodes"] if output["type"] == "output" and output["name"] != "__i3"
            for workspace in output["nodes"] if workspace["type"] == "workspace"]


def descendants(node):
    yield node
    for child in node["nodes"] + node["floating_nodes"]:
        yield from descendants(child)


def tiled(node):
    children = node["nodes"]
    if node["type"] == "con" and not children:
        return [node]
    return [view for child in children for view in tiled(child)]


def focus_command(tree):
    for _, workspace in on_screen(tree):
        for node in descendants(workspace):
            if node.get("focused"):
                if node["type"] in {"con", "floating_con"} and node.get("pid"):
                    return f'{selector(node["id"])} focus'
                return target(workspace["name"])
    return None


def toggle_sticky():
    tree = sway("get_tree")
    for _, workspace in on_screen(tree):
        floating = {child["id"] for child in workspace["floating_nodes"]}
        for node in descendants(workspace):
            if not node.get("focused") or not node.get("pid"):
                continue
            match = selector(node["id"])
            if node.get("sticky"):
                commands = [f"{match} sticky disable"]
                if STICKY_MARK in node.get("marks", []):
                    commands.extend([f"{match} unmark {STICKY_MARK}", f"{match} floating disable"])
            elif node["id"] in floating:
                commands = [f"{match} sticky enable"]
            else:
                commands = [f"{match} mark --add {STICKY_MARK}", f"{match} floating enable",
                            f"{match} sticky enable"]
            run(commands)
            return


def next_workspace(name, output, occupancy, locations):
    number = int(name) if name.isdecimal() else 0
    if 1 <= number <= 10:
        priority = [*range(number + 1, 11), *range(1, number)]
    else:
        priority = range(1, 11)
    for index in priority:
        candidate = str(index)
        if locations.get(candidate, output) == output and occupancy.get(candidate, 0) < LIMIT:
            return candidate
    index = 11
    while str(index) in locations:
        index += 1
    return str(index)


def overflow(spaces, incoming):
    occupancy = {workspace["name"]: len(tiled(workspace)) for _, workspace in spaces}
    locations = {workspace["name"]: output for output, workspace in spaces}
    commands = []
    for output, workspace in spaces:
        name = workspace["name"]
        if occupancy[name] <= LIMIT or name == STAGE:
            continue
        leaves = sorted(tiled(workspace), key=lambda node: (node["id"] == incoming, node["id"]))
        for leaf in leaves[LIMIT:]:
            new = next_workspace(name, output, occupancy, locations)
            if new not in locations:
                commands.append(target(name))
                locations[new] = output
            commands.append(f'{selector(leaf["id"])} move container to workspace {quote(new)}')
            occupancy[name] -= 1
            occupancy[new] = occupancy.get(new, 0) + 1
    return commands


def in_grid(workspace, count):
    if not count:
        return True
    if workspace["layout"] != "splith":
        return False
    sizes = []
    for column in workspace["nodes"]:
        leaves = tiled(column)
        if len(leaves) == 1 and column["id"] == leaves[0]["id"]:
            sizes.append(1)
        elif (column["layout"] == "splitv" and len(leaves) == len(column["nodes"]) == 2
              and all(not child["nodes"] for child in column["nodes"])):
            sizes.append(2)
        else:
            return False
    return sorted(sizes) == {1: [1], 2: [1, 1], 3: [1, 2], 4: [2, 2]}.get(count)


def grid_commands(workspace, ids):
    name = quote(workspace)
    commands = [f"{selector(node)} move container to workspace {quote(STAGE)}" for node in ids]
    left, *rest = ids
    commands.extend([target(workspace), f"{selector(left)} move container to workspace {name}",
                     f"{selector(left)} focus", "layout splith"])
    if rest:
        commands.append(f"{selector(rest[0])} move container to workspace {name}")
    for index in range(2, len(ids)):
        anchor = ids[index - 2]
        mark = f"{STAGE}_column_{index}"
        commands.extend([f"{selector(anchor)} focus", "splitv",
                         f"{selector(anchor)} mark --add {mark}",
                         f"{selector(ids[index])} move container to mark {mark}",
                         f"{selector(anchor)} unmark {mark}"])
    return commands


def normalize(incoming=None):
    tree = sway("get_tree")
    restore = focus_command(tree)
    restore_commands = [restore] if restore else []
    moves = overflow(on_screen(tree), incoming)
    if moves:
        run(moves + restore_commands)
        tree = sway("get_tree")
    for _, workspace in on_screen(tree):
        name = workspace["name"]
        leaves = tiled(workspace)
        if (name == STAGE or len(leaves) > LIMIT or in_grid(workspace, len(leaves))
                or any(leaf.get("fullscreen_mode") for leaf in leaves)):
            continue
        ids = sorted(leaf["id"] for leaf in leaves)
        try:
            run(grid_commands(name, ids) + restore_commands)
        except RuntimeError:
            # Keep windows on their original workspace if one closes mid-batch.
            pending = next((w for _, w in on_screen(sway("get_tree")) if w["name"] == STAGE), None)
            if pending:
                run([f'{selector(leaf["id"])} move container to workspace {quote(name)}'
                     for leaf in tiled(pending)] + restore_commands)
            raise


def handle(incoming=None):
    try:
        normalize(incoming)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Workspace grid: {error}", file=sys.stderr, flush=True)


def focus_sticky_on_empty_workspace():
    for _, workspace in on_screen(sway("get_tree")):
        if not workspace.get("focused"):
            continue
        floating = workspace["floating_nodes"]
        if tiled(workspace) or not floating or any(not node.get("sticky") for node in floating):
            return
        by_id = {node["id"]: node for node in floating}
        sticky = next((by_id[node] for node in workspace["focus"] if node in by_id), floating[0])
        run([f'{selector(sticky["id"])} focus'])
        return


def watch():
    lock = Path(os.environ["XDG_RUNTIME_DIR"]) / "sway-workspace-grid.lock"
    with lock.open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with subprocess.Popen(["swaymsg", "-r", "-m", "-t", "subscribe", '["window","workspace"]'],
                              text=True, stdout=subprocess.PIPE) as events:
            try:
                handle()
                for line in events.stdout:
                    event = json.loads(line)
                    if event.get("success") is False:
                        raise RuntimeError("Could not subscribe to Sway window events")
                    if event.get("change") == "focus" and "current" in event:
                        try:
                            focus_sticky_on_empty_workspace()
                        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                            print(f"Sticky focus: {error}", file=sys.stderr, flush=True)
                    if event.get("change") in CHANGES:
                        incoming = event.get("container", {}).get("id") if event["change"] != "close" else None
                        handle(incoming)
            finally:
                if events.poll() is None:
                    events.terminate()


if __name__ == "__main__":
    if sys.argv[1:] == ["sticky"]:
        toggle_sticky()
    elif sys.argv[1:] == ["watch"]:
        watch()
    else:
        sys.exit("Usage: workspace-grid.py {watch|sticky}")
