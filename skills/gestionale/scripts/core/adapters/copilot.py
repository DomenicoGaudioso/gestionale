"""GitHub Copilot CLI."""

from __future__ import annotations

import os
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, SPENDING, build_session, count, read_jsonl, to_ms

NAME = "Copilot"

IGNORED = ("session.", "system.", "instruction.")


def _root() -> Path:
    custom = os.environ.get("COPILOT_HOME")
    return Path(custom) if custom else Path.home() / ".copilot"


def find_files() -> list[Path]:
    return list((_root() / "session-state").glob("*/events.jsonl"))


def _read_so_far(data: dict) -> list:
    """Token nuovi e riletti di tutta la sessione: Copilot li scrive solo alla chiusura."""
    fresh = again = 0
    for model in (data.get("modelMetrics") or {}).values():
        usage = (model or {}).get("usage") or {}
        read, cached = count(usage.get("inputTokens"), usage.get("cacheReadTokens"))
        fresh += max(0, read - cached)
        again += cached
    return [fresh, again]


def read_file(path: Path) -> list:
    session_id = path.parent.name
    cwd = ""
    branch = ""
    request_kind = HUMAN
    events = []
    closed = [0, 0]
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
        if kind == "session.shutdown" and moment is not None:
            # Riaprendo la sessione il totale può continuare o ripartire da zero.
            total = _read_so_far(data)
            added = [new - old for new, old in zip(total, closed)]
            events.append((moment, SPENDING, "", [*(total if min(added) < 0 else added), 0]))
            closed = total
        if moment is None or kind.startswith(IGNORED):
            continue
        if kind == "user.message":
            if data.get("source") in (None, "user"):
                events.append((moment, request_kind, data.get("content") or "", 0, {"ramo": branch}))
            continue
        hints = {}
        if kind == "tool.execution_start" and data.get("toolName") in ("create", "edit", "str_replace_editor"):
            hints = {"scritti": [(data.get("arguments") or {}).get("path")]}
        tokens = [0, 0, *count(data.get("outputTokens"))] if kind == "assistant.message" else 0
        events.append((moment, ACTIVITY, "", tokens, hints))
    session = build_session(session_id, NAME, cwd, "", events)
    return [session] if session else []
