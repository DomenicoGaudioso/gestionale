"""OpenAI Codex: terminale, estensione e app desktop."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, read_jsonl, to_ms

NAME = "Codex"

IGNORED_RECORDS = ("session_meta", "turn_context", "world_state")
IGNORED_EVENTS = ("thread_settings_applied",)


def _root() -> Path:
    custom = os.environ.get("CODEX_HOME")
    if custom:
        return Path(custom)
    return Path.home() / ".codex"


def find_files() -> list[Path]:
    root = _root()
    files = list((root / "sessions").glob("**/rollout-*.jsonl"))
    files.extend((root / "archived_sessions").glob("**/rollout-*.jsonl"))
    return files


def _item_text(item: dict) -> str:
    parts = []
    for block in item.get("content") or []:
        if isinstance(block, dict):
            parts.append(block.get("text") or "")
    return "\n".join(parts)


PATCHED_FILE = re.compile(r"\*\*\* (?:Add|Update|Delete) File: ([^\n\\]+)")


def _files_touched(payload: dict) -> dict:
    """File modificati, nei tre modi in cui le versioni di Codex li registrano."""
    item = payload.get("item") or {}
    changes = item.get("changes") if item.get("type") == "FileChange" else payload.get("changes")
    if isinstance(changes, dict):
        return {"scritti": list(changes)}
    text = payload.get("arguments") or payload.get("input")
    if isinstance(text, str) and "*** " in text:
        return {"scritti": PATCHED_FILE.findall(text)}
    return {}


def read_file(path: Path) -> list:
    session_id = path.stem
    cwd = ""
    branch = ""
    automatic_session = False
    automatic_turn = False
    requests = []
    fallback_requests = []
    events = []
    for record in read_jsonl(path):
        payload = record.get("payload") or {}
        kind = record.get("type")
        if kind == "session_meta":
            session_id = payload.get("id") or session_id
            cwd = cwd or payload.get("cwd") or ""
            branch = (payload.get("git") or {}).get("branch") or ""
            from_exec = payload.get("originator") == "codex_exec" or payload.get("source") == "exec"
            from_agent = isinstance(payload.get("source"), dict)
            from_agent = from_agent or payload.get("thread_source") not in (None, "user")
            automatic_session = from_exec or from_agent
            continue
        if kind in IGNORED_RECORDS:
            continue
        moment = to_ms(record.get("timestamp"))
        if moment is None:
            continue
        subtype = payload.get("type")
        if kind == "event_msg" and subtype in IGNORED_EVENTS:
            continue
        if kind == "event_msg" and subtype == "task_started":
            trigger = (payload.get("turn_attribution") or {}).get("turn_trigger")
            automatic_turn = trigger not in (None, "user")
            continue
        request_kind = AUTOMATIC if automatic_session or automatic_turn else HUMAN
        # Formato corrente: item_completed con un elemento UserMessage.
        item = payload.get("item") or {}
        if kind == "event_msg" and subtype == "item_completed" and item.get("type") == "UserMessage":
            requests.append((moment, request_kind, _item_text(item), 0, {"ramo": branch}))
            continue
        # Formato precedente: evento user_message.
        if kind == "event_msg" and subtype == "user_message":
            requests.append((moment, request_kind, payload.get("message") or "", 0, {"ramo": branch}))
            continue
        if kind == "response_item" and payload.get("role") == "user":
            text = _item_text(payload)
            if not text.lstrip().startswith("<"):
                fallback_requests.append((moment, request_kind, text, 0, {"ramo": branch}))
            continue
        if kind == "response_item" and payload.get("role") == "developer":
            continue
        tokens = 0
        if kind == "event_msg" and subtype == "token_count":
            usage = (payload.get("info") or {}).get("last_token_usage") or {}
            tokens = usage.get("output_tokens") or 0
        events.append((moment, ACTIVITY, "", tokens, _files_touched(payload)))
    events.extend(_without_duplicates(requests or fallback_requests))
    session = build_session(session_id, NAME, cwd, "", events)
    return [session] if session else []


def _without_duplicates(requests: list) -> list:
    """Alcune versioni scrivono la stessa richiesta in entrambi i formati."""
    kept = []
    for request in sorted(requests, key=lambda item: item[0]):
        if kept and request[2] == kept[-1][2] and request[0] - kept[-1][0] < 2000:
            continue
        kept.append(request)
    return kept
