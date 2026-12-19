"""Kimi Code."""

from __future__ import annotations

import json
from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, SPENDING, build_session, count, read_jsonl

NAME = "Kimi Code"

WORK = ("context.append_loop_event", "turn.ended")


def find_files() -> list[Path]:
    return list((Path.home() / ".kimi-code" / "sessions").glob("*/*/agents/main/wire.jsonl"))


def _tokens_of(record: dict) -> list:
    usage = (record.get("event") or {}).get("usage") or {}
    fresh, saved, again, output = count(
        usage.get("inputOther"), usage.get("inputCacheCreation"), usage.get("inputCacheRead"), usage.get("output")
    )
    return [fresh + saved, again, output]


def _secondary_agents(folder: Path) -> list:
    """I token degli altri agenti della sessione: il loro tempo cade già nel lavoro del principale."""
    events = []
    for file in folder.glob("agents/*/wire.jsonl"):
        if file.parent.name == "main":
            continue
        for record in read_jsonl(file):
            if record.get("type") in WORK and isinstance(record.get("time"), (int, float)):
                events.append((int(record["time"]), SPENDING, "", _tokens_of(record)))
    return events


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
        events.append((int(moment), ACTIVITY, "", _tokens_of(record), hints))
    if events:
        events.extend(_secondary_agents(folder))
    session = build_session(state.get("id") or folder.name, NAME, state.get("cwd") or "", title, events)
    return [session] if session else []
