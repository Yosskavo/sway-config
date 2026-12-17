"""Keep Mako notifications in a bounded local archive across desktop sessions."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

MAX_ENTRIES = 200
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
DB = STATE / "sway-notifications/history.sqlite3"
FIELDS = {"app_name": 128, "app_icon": 4096, "desktop_entry": 256,
          "summary": 512, "body": 8192}


@contextmanager
def database():
    DB.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(DB, os.O_RDWR | os.O_CREAT, 0o600)
    os.close(fd)
    conn = sqlite3.connect(DB, timeout=4)
    try:
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("""CREATE TABLE IF NOT EXISTS notifications (
            session TEXT NOT NULL, id INTEGER NOT NULL, observed INTEGER NOT NULL,
            payload TEXT NOT NULL, PRIMARY KEY (session, id))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS archive_state (
            key TEXT PRIMARY KEY, value INTEGER NOT NULL)""")
        with conn:
            yield conn
    finally:
        conn.close()


def saved_notifications():
    if not DB.exists():
        return []
    with database() as conn:
        rows = conn.execute("SELECT payload FROM notifications ORDER BY observed DESC")
        return [json.loads(row[0]) for row in rows]


def clear_history():
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM notifications")
        conn.execute("INSERT OR REPLACE INTO archive_state VALUES ('cleared_at', ?)",
                     (time.time_ns(),))


def store(session, entries):
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cleared = conn.execute("SELECT value FROM archive_state WHERE key = 'cleared_at'").fetchone()
        for observed, entry in entries:
            if cleared and observed <= cleared[0]:
                continue
            payload = {key: str(entry.get(key) or "")[:limit] for key, limit in FIELDS.items()}
            conn.execute("""INSERT INTO notifications VALUES (?, ?, ?, ?)
                ON CONFLICT(session, id) DO UPDATE SET
                    observed=excluded.observed, payload=excluded.payload
                WHERE excluded.observed >= notifications.observed""",
                         (session, entry["id"], observed, json.dumps(payload)))
        conn.execute("""DELETE FROM notifications WHERE rowid IN (
            SELECT rowid FROM notifications ORDER BY observed DESC LIMIT -1 OFFSET ?)""",
                     (MAX_ENTRIES,))


def bus_key():
    def dbus(method, *args):
        value = subprocess.check_output([
            "busctl", "--user", "--json=short", "call", "org.freedesktop.DBus",
            "/org/freedesktop/DBus", "org.freedesktop.DBus", method, *args,
        ], timeout=2, stderr=subprocess.DEVNULL)
        return json.loads(value)["data"][0]

    bus = dbus("GetId")
    owner = dbus("GetNameOwner", "s", "org.freedesktop.Notifications")
    return f"{bus}/{owner}"


def mako_notifications(command):
    raw = subprocess.check_output(["makoctl", command, "-j"], timeout=2,
                                  stderr=subprocess.DEVNULL)
    payload = json.loads(raw)
    if isinstance(payload, list):
        return payload
    return [{key.replace("-", "_"): field.get("data") for key, field in item.items()}
            for item in payload["data"][0]]


def record(identifier, observed):
    session = bus_key()
    for command in ("list", "history"):
        for entry in mako_notifications(command):
            if entry["id"] == identifier:
                store(session, [(observed, entry)])
                return


def seed(observed):
    session = bus_key()
    active = mako_notifications("list")
    active_ids = {entry["id"] for entry in active}
    recent = [entry for entry in mako_notifications("history") if entry["id"] not in active_ids]
    entries = active + recent
    if entries:
        store(session, [(observed - index, entry) for index, entry in enumerate(entries)])


if __name__ == "__main__":
    observed = time.time_ns()
    try:
        if sys.argv[1:] == ["seed"]:
            seed(observed)
        elif len(sys.argv) == 2:
            record(int(sys.argv[1]), observed)
        else:
            sys.exit("Usage: notification_archive.py {NOTIFICATION_ID|seed}")
    except (OSError, ValueError, KeyError, IndexError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"Notification archive: {error}", file=sys.stderr)
        sys.exit(1)
