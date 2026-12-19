"""Qwen Code."""

from __future__ import annotations

import json
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, count, read_jsonl, to_ms

NAME = "Qwen Code"


def find_files() -> list[Path]:
    return list((Path.home() / ".qwen" / "projects").glob("*/chats/*.jsonl"))


def _title(path: Path) -> str:
    """Titolo scelto dallo strumento: quello ricavato dalla richiesta non aggiunge nulla."""
    try:
        record = json.loads(path.with_name(path.stem + ".title.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return "" if record.get("source") == "prompt" else record.get("displayName") or ""


def _tokens_of(usage: dict) -> list:
    """Nei token letti ci sono anche quelli riletti. Il ragionamento a volte è nella risposta, a volte solo nel totale."""
    read, again, answer, total = count(
        *(usage.get(f"{key}TokenCount") for key in ("prompt", "cachedContent", "candidates", "total"))
    )
    return [max(0, read - again), again, max(answer, total - read)]


def read_file(path: Path) -> list:
    session_id = path.stem
    cwd = ""
    events = []
    for record in read_jsonl(path):
        moment = to_ms(record.get("timestamp"))
        if moment is None or record.get("type") == "system":
            continue
        session_id = record.get("sessionId") or session_id
        cwd = cwd or record.get("cwd") or ""
        parts = [part for part in (record.get("message") or {}).get("parts") or [] if isinstance(part, dict)]
        if record.get("type") == "user":
            text = "\n".join(part.get("text") or "" for part in parts)
            person = record.get("provenance") in (None, "real_user")
            events.append((moment, HUMAN if person else AUTOMATIC, text, 0, {"ramo": record.get("gitBranch")}))
            continue
        written = []
        for part in parts:
            call = part.get("functionCall") or {}
            if call.get("name") in ("write_file", "edit", "replace"):
                written.append((call.get("args") or {}).get("file_path"))
        events.append((moment, ACTIVITY, "", _tokens_of(record.get("usageMetadata") or {}), {"scritti": written}))
    session = build_session(session_id, NAME, cwd, _title(path), events)
    return [session] if session else []
