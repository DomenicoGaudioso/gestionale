"""OpenCode: le conversazioni stanno in un archivio SQLite."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .base import ACTIVITY, HUMAN, SPENDING, build_session, count

NAME = "OpenCode"


def find_files() -> list[Path]:
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    database = root / "opencode" / "opencode.db"
    return [database] if database.exists() else []


def watch_files(path: Path) -> list[Path]:
    """Le scritture recenti stanno nel file -wal: anche quello dice se c'è del nuovo."""
    return [path, path.with_name(path.name + "-wal")]


def read_file(path: Path) -> list:
    sessions = []
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as database:
        rows = database.execute("select id, directory, title, parent_id from session").fetchall()
        parents = {session_id: parent for session_id, _directory, _title, parent in rows}
        secondary = {}
        for session_id, parent in parents.items():
            if parent:
                # Agente secondario: il suo tempo cade già nella sessione principale, i suoi token no.
                while parents.get(parent):
                    parent = parents[parent]
                spent = [(item[0], SPENDING, "", item[3]) for item in _events(database, session_id) if item[3]]
                secondary.setdefault(parent, []).extend(spent)
        for session_id, directory, title, parent in rows:
            if parent:
                continue
            events = _events(database, session_id)
            session = build_session(session_id, NAME, directory, title, events and events + secondary.get(session_id, []))
            if session:
                sessions.append(session)
    return sessions


def _tokens_of(usage: dict) -> list:
    cache = usage.get("cache") or {}
    fresh, saved, again, answer, thoughts = count(
        usage.get("input"), cache.get("write"), cache.get("read"), usage.get("output"), usage.get("reasoning")
    )
    return [fresh + saved, again, answer + thoughts]


def _events(database, session_id: str) -> list:
    roles = {}
    for message_id, data in database.execute("select id, data from message where session_id = ?", (session_id,)):
        roles[message_id] = json.loads(data)
    events = []
    query = "select message_id, time_created, time_updated, data from part where session_id = ? order by time_created"
    asked = set()
    for message_id, created, updated, data in database.execute(query, (session_id,)):
        message = roles.get(message_id) or {}
        part = json.loads(data)
        if message.get("role") == "user":
            if part.get("type") == "text" and not part.get("synthetic") and message_id not in asked:
                asked.add(message_id)
                events.append((created, HUMAN, (part.get("text") or "").strip('"'), 0))
            continue
        hints = {"scritti": part.get("files")} if part.get("type") == "patch" else {}
        events.append((created, ACTIVITY, "", _tokens_of(part["tokens"]) if part.get("tokens") else 0, hints))
        if updated > created:
            events.append((updated, ACTIVITY, "", 0))
    return events
