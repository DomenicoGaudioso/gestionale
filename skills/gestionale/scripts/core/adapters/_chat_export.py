"""Conversazioni esportate da claude.ai e ChatGPT (conversations.json o lo .zip che lo contiene).

Non viene letto in automatico: si usa con il comando `importa`.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from ..i18n import t
from ..storage import GestionaleError
from .base import ACTIVITY, HUMAN, build_session, to_ms


def _documents(path: Path) -> list:
    if path.suffix.lower() != ".zip":
        return [json.loads(path.read_text(encoding="utf-8"))]
    documents = []
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            base = name.rsplit("/", 1)[-1]
            if base.startswith("conversations") and base.endswith(".json"):
                documents.append(json.loads(archive.read(name).decode("utf-8")))
    return documents


def _claude(conversation: dict):
    events = []
    for message in conversation.get("chat_messages") or []:
        moment = to_ms(message.get("created_at"))
        if moment is None:
            continue
        kind = HUMAN if message.get("sender") == "human" else ACTIVITY
        events.append((moment, kind, message.get("text") or "", 0))
    return build_session(conversation.get("uuid") or "", "Claude chat", "", conversation.get("name") or "", events)


def _chatgpt(conversation: dict):
    events = []
    for node in (conversation.get("mapping") or {}).values():
        message = (node or {}).get("message") or {}
        role = (message.get("author") or {}).get("role")
        moment = to_ms(message.get("create_time"))
        if moment is None or role == "system":
            continue
        parts = (message.get("content") or {}).get("parts") or []
        text = " ".join(part for part in parts if isinstance(part, str))
        events.append((moment, HUMAN if role == "user" else ACTIVITY, text, 0))
    session_id = conversation.get("conversation_id") or conversation.get("id") or ""
    return build_session(session_id, "ChatGPT", "", conversation.get("title") or "", events)


def read_export(path: Path) -> list:
    if not path.exists():
        raise GestionaleError(t("Cannot find the file {path}.", path=path))
    try:
        documents = _documents(path)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        raise GestionaleError(t("Cannot read {name}: {error}", name=path.name, error=error)) from error
    sessions = []
    recognized = False
    for document in documents:
        for conversation in document if isinstance(document, list) else []:
            session = None
            if "chat_messages" in conversation:
                recognized = True
                session = _claude(conversation)
            elif "mapping" in conversation:
                recognized = True
                session = _chatgpt(conversation)
            if session and session.id:
                sessions.append(session)
    if not recognized:
        raise GestionaleError(
            t("{name} contains no claude.ai or ChatGPT conversations. The file needed is conversations.json, or the .zip of the export.", name=path.name)
        )
    return sessions
