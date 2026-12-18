"""Kimi Code."""

from __future__ import annotations

import json
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, read_jsonl

NAME = "Kimi Code"

WORK = ("context.append_loop_event", "turn.ended")


def find_files() -> list[Path]:
    return list((Path.home() / ".kimi-code" / "sessions").glob("*/*/agents/main/wire.jsonl"))


def read_file(path: Path) -> list:
    folder = path.parents[2]
    try:
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    title = state.get("title") or "" if state.get("isCustomTitle") else ""
    events = []
    for record in read_jsonl(path):
        moment = record.get("time")
        if not isinstance(moment, (int, float)):
            continue
        kind = record.get("type")
        if kind == "turn.prompt":
            person = (record.get("origin") or {}).get("kind") in (None, "user")
            text = "\n".join(part.get("text") or "" for part in record.get("input") or [] if isinstance(part, dict))
            events.append((int(moment), HUMAN if person else AUTOMATIC, text, 0))
            continue
        if kind not in WORK:
            continue
        event = record.get("event") or {}
        hints = {}
        if event.get("type") == "tool.call" and event.get("name") in ("Write", "Edit", "MultiEdit"):
            hints = {"scritti": [(event.get("args") or {}).get("path")]}
        tokens = (event.get("usage") or {}).get("output") or 0
        events.append((int(moment), ACTIVITY, "", tokens, hints))
    session = build_session(state.get("id") or folder.name, NAME, state.get("cwd") or "", title, events)
    return [session] if session else []
