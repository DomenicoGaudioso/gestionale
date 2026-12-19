"""Gemini CLI di Google."""

from __future__ import annotations

import json
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, count, read_jsonl, to_ms

NAME = "Gemini CLI"


def _root() -> Path:
    return Path.home() / ".gemini"


def find_files() -> list[Path]:
    files = list((_root() / "tmp").glob("*/chats/session-*.jsonl"))
    files.extend((_root() / "tmp").glob("*/chats/session-*.json"))
    return files


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _working_folder(path: Path) -> str:
    project_folder = path.parent.parent
    marker = project_folder / ".project_root"
    if marker.exists():
        return marker.read_text(encoding="utf-8", errors="replace").strip()
    known = (_load(_root() / "projects.json") or {}).get("projects") or {}
    for folder, slug in known.items():
        if slug == project_folder.name:
            return folder
    return ""


def _typed_sessions(path: Path) -> set | None:
    """Sessioni con richieste digitate: quelle avviate da script non compaiono in logs.json."""
    logs = _load(path.parent.parent / "logs.json")
    if not isinstance(logs, list):
        return None
    return {entry.get("sessionId") for entry in logs if isinstance(entry, dict)}


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""


def _files_touched(record: dict) -> dict:
    hints = {"scritti": [], "letti": []}
    for call in record.get("toolCalls") or []:
        name = (call.get("args") or {}).get("file_path") or (call.get("args") or {}).get("absolute_path")
        if call.get("name") in ("write_file", "replace", "edit"):
            hints["scritti"].append(name)
        elif call.get("name") == "read_file":
            hints["letti"].append(name)
    return hints


def _tokens_of(usage: dict) -> list:
    """Gemini comprende nei token letti anche quelli riletti, e conta a parte il ragionamento."""
    read, again, tools, answer, thoughts = count(*(usage.get(key) for key in ("input", "cached", "tool", "output", "thoughts")))
    return [max(0, read - again) + tools, again, answer + thoughts]


def read_file(path: Path) -> list:
    if path.suffix == ".jsonl":
        records = list(read_jsonl(path))
    else:
        document = _load(path) or {}
        records = [document, *(document.get("messages") or [])]
    session_id = path.stem
    title = ""
    messages = {}
    for record in records:
        session_id = record.get("sessionId") or session_id
        title = (record.get("$set") or {}).get("summary") or record.get("summary") or title
        if record.get("type") and record.get("timestamp"):
            messages[record.get("id") or len(messages)] = record
    typed = _typed_sessions(path)
    automatic = typed is not None and session_id not in typed
    events = []
    for record in messages.values():
        moment = to_ms(record["timestamp"])
        if moment is None:
            continue
        text = _text_of(record.get("content"))
        if record["type"] == "user":
            if text.lstrip().startswith("<session_context>"):
                continue
            if not text.strip():
                # Risultato di uno strumento, non una richiesta.
                events.append((moment, ACTIVITY, "", 0))
                continue
            events.append((moment, AUTOMATIC if automatic else HUMAN, text, 0))
            continue
        events.append((moment, ACTIVITY, "", _tokens_of(record.get("tokens") or {}), _files_touched(record)))
    session = build_session(session_id, NAME, _working_folder(path), title, events)
    return [session] if session else []
