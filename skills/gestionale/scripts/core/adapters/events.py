"""Strumenti senza un adattatore proprio, collegati con il comando `evento`.

Qualsiasi programma che permetta di lanciare un comando (hook) può scrivere qui:

    gestionale.py evento utente --strumento Cursor --cartella . --sessione 123
    gestionale.py evento ia     --strumento Cursor --sessione 123
"""

from __future__ import annotations

from pathlib import Path

from ..storage import data_dir
from .base import ACTIVITY, HUMAN, build_session, read_jsonl

NAME = "Eventi"


def find_files() -> list[Path]:
    return list((data_dir() / "eventi").glob("*.jsonl"))


def read_file(path: Path) -> list:
    grouped = {}
    for record in read_jsonl(path):
        key = (record.get("strumento") or "Altro", record.get("sessione") or "unica")
        group = grouped.setdefault(key, {"cartella": "", "eventi": []})
        group["cartella"] = group["cartella"] or record.get("cartella") or ""
        kind = HUMAN if record.get("tipo") == "utente" else ACTIVITY
        group["eventi"].append((int(record["ora"]), kind, record.get("testo") or "", 0))
    sessions = []
    for (tool, session_id), group in grouped.items():
        session = build_session(f"{tool}-{session_id}", tool, group["cartella"], "", group["eventi"])
        if session:
            sessions.append(session)
    return sessions
