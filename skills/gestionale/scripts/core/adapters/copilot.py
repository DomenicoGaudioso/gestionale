"""GitHub Copilot CLI."""

from __future__ import annotations

import os
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, read_jsonl, to_ms

NAME = "Copilot"

IGNORED = ("session.", "system.", "instruction.")


def _root() -> Path:
    custom = os.environ.get("COPILOT_HOME")
    return Path(custom) if custom else Path.home() / ".copilot"


def find_files() -> list[Path]:
    return list((_root() / "session-state").glob("*/events.jsonl"))


def read_file(path: Path) -> list:
    session_id = path.parent.name
    cwd = ""
    branch = ""
    request_kind = HUMAN
    events = []
    for record in read_jsonl(path):
        kind = record.get("type") or ""
        data = record.get("data") or {}
        if kind == "session.start":
            session_id = data.get("sessionId") or session_id
            cwd = (data.get("context") or {}).get("cwd") or cwd
        if kind == "session.context_changed":
            cwd = cwd or data.get("cwd") or ""
            branch = data.get("branch") or branch
        if kind == "system.message" and "non-interactive mode" in str(data.get("content"))[:600]:
            # Lanciato da uno script con -p: il messaggio di sistema arriva dopo la richiesta.
            request_kind = AUTOMATIC
            events = [(item[0], AUTOMATIC, *item[2:]) if item[1] == HUMAN else item for item in events]
        moment = to_ms(record.get("timestamp"))
        if moment is None or kind.startswith(IGNORED):
            continue
        if kind == "user.message":
            if data.get("source") in (None, "user"):
                events.append((moment, request_kind, data.get("content") or "", 0, {"ramo": branch}))
            continue
        hints = {}
        if kind == "tool.execution_start" and data.get("toolName") in ("create", "edit", "str_replace_editor"):
            hints = {"scritti": [(data.get("arguments") or {}).get("path")]}
        tokens = data.get("outputTokens") or 0 if kind == "assistant.message" else 0
        events.append((moment, ACTIVITY, "", tokens, hints))
    session = build_session(session_id, NAME, cwd, "", events)
    return [session] if session else []
