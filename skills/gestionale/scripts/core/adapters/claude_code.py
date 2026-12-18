"""Claude Code: terminale, VS Code e scheda Code dell'app desktop."""

from __future__ import annotations

import os
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, read_jsonl, to_ms

NAME = "Claude Code"

# Righe voluminose che non servono per contare il tempo.
SKIP = (
    '{"type":"api-request',
    '{"type":"file-history-snapshot"',
    '{"type":"queue-operation"',
)

NOT_A_REQUEST = (
    "<task-notification",
    "<local-command-stdout",
    "<local-command-stderr",
    "<local-command-caveat",
    "<bash-stdout",
    "<bash-stderr",
    "<system-reminder",
    "[Request interrupted",
)


def _roots() -> list[Path]:
    candidates = []
    custom = os.environ.get("CLAUDE_CONFIG_DIR")
    if custom:
        candidates.append(Path(custom))
    candidates.append(Path.home() / ".claude")
    unique = []
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    return unique


def find_files() -> list[Path]:
    files = []
    for root in _roots():
        # Solo il primo livello: le sottocartelle contengono gli agenti secondari,
        # il cui lavoro cade già dentro il turno della sessione principale.
        files.extend((root / "projects").glob("*/*.jsonl"))
    return files


def _text_of(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts)
    return ""


def _has_tool_result(message: dict) -> bool:
    content = message.get("content")
    if not isinstance(content, list):
        return False
    return any(isinstance(block, dict) and block.get("type") == "tool_result" for block in content)


def _kind_of(record: dict) -> str:
    message = record.get("message") or {}
    if record.get("isMeta") or record.get("isCompactSummary"):
        return ACTIVITY
    if "toolUseResult" in record or _has_tool_result(message):
        return ACTIVITY
    text = _text_of(message).lstrip()
    if text.startswith("<task-notification"):
        return AUTOMATIC
    if text.startswith(NOT_A_REQUEST):
        return ACTIVITY
    origin = record.get("origin")
    if isinstance(origin, dict) and origin.get("kind"):
        return HUMAN if origin["kind"] == "human" else AUTOMATIC
    if record.get("promptSource") in ("sdk", "system"):
        return AUTOMATIC
    if str(record.get("entrypoint") or "").startswith("sdk"):
        return AUTOMATIC
    return HUMAN


WRITE_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")


def _files_touched(message: dict) -> dict:
    written = []
    read = []
    content = message.get("content")
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        values = block.get("input") or {}
        name = values.get("file_path") or values.get("notebook_path")
        if block.get("name") in WRITE_TOOLS:
            written.append(name)
        elif block.get("name") == "Read":
            read.append(name)
    return {"scritti": written, "letti": read}


def read_file(path: Path) -> list:
    events = []
    cwd = ""
    ai_title = ""
    custom_title = ""
    counted = set()
    for record in read_jsonl(path, SKIP):
        kind = record.get("type")
        if kind == "ai-title":
            ai_title = record.get("aiTitle") or record.get("title") or ai_title
            continue
        if kind == "custom-title":
            custom_title = record.get("customTitle") or record.get("title") or custom_title
            continue
        if kind == "summary":
            ai_title = ai_title or record.get("summary") or ""
            continue
        if kind not in ("user", "assistant"):
            continue
        if record.get("isSidechain"):
            continue
        moment = to_ms(record.get("timestamp"))
        if moment is None:
            continue
        cwd = cwd or record.get("cwd") or ""
        if kind == "user":
            hints = {"ramo": record.get("gitBranch")}
            events.append((moment, _kind_of(record), _text_of(record.get("message") or {}), 0, hints))
            continue
        message = record.get("message") or {}
        tokens = 0
        # La stessa risposta occupa più righe: i token si contano una volta sola.
        if message.get("id") not in counted:
            counted.add(message.get("id"))
            tokens = (message.get("usage") or {}).get("output_tokens") or 0
        events.append((moment, ACTIVITY, "", tokens, _files_touched(message)))
    session = build_session(path.stem, NAME, cwd, custom_title or ai_title, events)
    return [session] if session else []
