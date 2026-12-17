#!/usr/bin/env python3
"""Search project contents interactively and open matches at their location."""

import base64
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys


def text_bytes(field):
    if "text" in field:
        return field["text"].encode()
    return base64.b64decode(field["bytes"])


def display(text):
    return "".join(character if character.isprintable() else " " for character in text)


def match_rows(query):
    if not query:
        return
    command = ["rg", "--no-config", "--json", "--smart-case", "--hidden",
               "--glob", "!.git", "--", query, "."]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as rg:
        try:
            for line in rg.stdout:
                result = json.loads(line)
                if result["type"] != "match":
                    continue
                match = result["data"]
                path = os.fsdecode(text_bytes(match["path"])).removeprefix("./")
                number = match["line_number"]
                column = match["submatches"][0]["start"] + 1
                identity = base64.urlsafe_b64encode(json.dumps([path, number, column]).encode())
                snippet = display(text_bytes(match["lines"]).decode(errors="replace").rstrip())
                label = f"\x1b[38;2;122;162;247m{display(path)}:{number}\x1b[0m  {snippet[:400]}"
                sys.stdout.buffer.write(identity + b"\t" + label.encode() + b"\0")
            sys.stdout.buffer.flush()
        except BrokenPipeError:
            rg.terminate()
            sys.stdout = open(os.devnull, "w")


def match_location(identity):
    return json.loads(base64.urlsafe_b64decode(identity))


def preview(identity):
    path, line, _ = match_location(identity)
    return subprocess.call(["bat", "--color=always", "--paging=never", "--style=numbers",
                            f"--line-range={max(1, line - 18)}:{line + 50}",
                            f"--highlight-line={line}", "--", path])


def project_root():
    if shutil.which("git"):
        result = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                                capture_output=True, timeout=3)
        if result.returncode == 0:
            return Path(os.fsdecode(result.stdout.rstrip(b"\n")))
    return Path.cwd()


def search(initial):
    for program in ("rg", "fzf", "bat", "nvim"):
        if not shutil.which(program):
            sys.exit(f"Project search requires {program}.")
    os.chdir(project_root())
    helper = [sys.executable, str(Path(__file__).resolve())]
    find = shlex.join([*helper, "--matches"]) + " {q}"
    show = shlex.join([*helper, "--preview"]) + " {1}"
    selected = subprocess.run([
        "fzf", "--disabled", "--read0", "--print0", "--ansi", "--no-multi", "--delimiter=\t",
        "--with-nth=2..", "--prompt=Search project › ", "--query=" + initial,
        "--bind=change:reload:" + find, "--bind=start:reload:" + find,
        "--preview=" + show, "--preview-window=right,56%,border-left",
    ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    if selected.returncode:
        return 0 if selected.returncode in (1, 130) else selected.returncode
    if not selected.stdout:
        return 0
    path, line, column = match_location(selected.stdout.split(b"\t", 1)[0])
    return subprocess.call(["nvim", "-c", f"call cursor({line}, {column})", "--", path])


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "--matches":
        match_rows(args[1])
    elif len(args) == 2 and args[0] == "--preview":
        sys.exit(preview(args[1]))
    else:
        sys.exit(search(" ".join(args)))
