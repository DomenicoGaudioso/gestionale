"""Raccolta: dai registri degli strumenti di IA al registro delle ore."""

from __future__ import annotations

import time
from pathlib import Path

from . import adapters
from .adapters.base import normalize_path
from .storage import STORE_VERSION, data_dir


def merge_turns(old: list, new: list) -> list:
    """Unisce due letture della stessa sessione senza perdere turni già salvati."""
    merged = {turn[0]: list(turn) for turn in old}
    for turn in new:
        merged[turn[0]] = list(turn)
    return [merged[start] for start in sorted(merged)]


def store_session(store: dict, session, source: str = "") -> None:
    folder = normalize_path(session.cwd)
    own = normalize_path(str(data_dir()))
    if folder == own or folder.startswith(own + "/"):
        # È l'analisi automatica di questo stesso programma: non è lavoro.
        return
    record = session.to_dict()
    record["registro"] = source
    known = store["sessioni"].get(session.id)
    if known:
        record["turni"] = merge_turns(known["turni"], record["turni"])
        record["titolo"] = record["titolo"] or known.get("titolo", "")
        record["prima_richiesta"] = known.get("prima_richiesta") or record["prima_richiesta"]
        record["cartella"] = known.get("cartella") or record["cartella"]
        # La radice già trovata vale anche se la cartella è stata poi spostata.
        record["radice"] = known.get("radice") or record["radice"]
        if known.get("limiti"):
            record.setdefault("limiti", known["limiti"])
    store["sessioni"][session.id] = record


def collect(store: dict) -> dict:
    """Legge solo i file nuovi o cambiati. Restituisce il resoconto della raccolta."""
    if store["versione"] != STORE_VERSION:
        # Formato del registro cambiato: rilegge tutto, senza perdere ciò che non è più su disco.
        store["file"] = {}
        store["versione"] = STORE_VERSION
    read = 0
    errors = []
    tools = {}
    for adapter in adapters.load_all():
        files = adapter.find_files()
        tools[adapter.NAME] = len(files)
        for path in files:
            key = str(path)
            watched = adapter.watch_files(path) if hasattr(adapter, "watch_files") else [path]
            signature = []
            for item in watched:
                try:
                    status = item.stat()
                except OSError:
                    continue
                signature += [int(status.st_mtime), status.st_size]
            if not signature:
                continue
            if store["file"].get(key) == signature:
                continue
            try:
                sessions = adapter.read_file(path)
            except Exception as error:  # un registro illeggibile non deve fermare gli altri
                errors.append(f"{adapter.NAME}: {path.name}: {error}")
                continue
            for session in sessions:
                store_session(store, session, key)
            store["file"][key] = signature
            read += 1
        # I file spariti restano nel registro delle ore ma non nella cache.
    store["file"] = {key: value for key, value in store["file"].items() if _exists(key)}
    store["ultima_raccolta"] = int(time.time() * 1000)
    return {"letti": read, "strumenti": tools, "errori": errors}


def _exists(path: str) -> bool:
    try:
        return Path(path).exists()
    except OSError:
        return False
