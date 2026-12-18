"""Di chi è ogni richiesta: commessa e attività.

La commessa viene dalla cartella. L'attività, cioè su cosa si stava lavorando dentro
la commessa, si riconosce richiesta per richiesta, così una stessa sessione può
contenerne molte. Vale la prima indicazione disponibile:

1. ciò che ha deciso l'utente;
2. ciò che ha capito l'analisi automatica;
3. gli indizi: ramo di lavoro, cartella o file toccati, attività appena precedente.
"""

from __future__ import annotations

import re
import tempfile
from collections import Counter
from pathlib import Path

from .adapters.base import normalize_path

UNASSIGNED = "Senza commessa"
GENERIC = "Varie"

USER = "utente"
AUTO = "ia"

# Cartelle che contengono il lavoro ma non dicono di che lavoro si tratta.
CONTAINERS = {
    "src", "app", "apps", "lib", "libs", "packages", "modules", "services", "source", "sources", "code",
    "progetti", "projects", "lavori", "clienti", "commesse", "tests", "test", "main", "public", "static",
    "skills", "scripts", "core", "elaborati",
}  # fmt: skip
NAMES = {
    "readme": "Documentazione",
    "leggimi": "Documentazione",
    "docs": "Documentazione",
    "doc": "Documentazione",
    "changelog": "Documentazione",
    "claude": "Configurazione",
    "agents": "Configurazione",
    "requirements": "Configurazione",
    "pyproject": "Configurazione",
    "package": "Configurazione",
    "package-lock": "Configurazione",
}
MAIN_BRANCHES = {"main", "master", "develop", "dev", "trunk", "head", ""}
ISSUE = re.compile(r"(?<![\w/])#(\d{1,6})\b|\b([A-Z][A-Z0-9]{1,9}-\d{1,6})\b")
STANDARDS = re.compile(r"^(UNI|EN|ISO|NTC|DM|DIN|ACI|AISC|UTF|SHA|GPT|MD|RFC)-", re.I)


# --- Commessa ---------------------------------------------------------------


def project_of(session_id: str, session: dict, config: dict, overrides: dict) -> str:
    """Commessa di una sessione: scelta manuale, cartella, parole chiave, nome cartella."""
    chosen = (overrides.get(session_id) or {}).get("progetto")
    if chosen:
        return chosen
    root = normalize_path(session.get("radice") or session.get("cartella"))
    folder = normalize_path(session.get("cartella"))
    best = ""
    best_length = -1
    for name, settings in config["progetti"].items():
        for candidate in settings.get("cartelle") or []:
            prefix = normalize_path(candidate)
            for path in (root, folder):
                inside = path == prefix or path.startswith(prefix + "/")
                if prefix and inside and len(prefix) > best_length:
                    best = name
                    best_length = len(prefix)
    if best:
        return best
    text = f"{session.get('titolo', '')} {session.get('prima_richiesta', '')}".lower()
    for name, settings in config["progetti"].items():
        for word in settings.get("parole") or []:
            if word and word.lower() in text:
                return name
    if not root or is_generic(root):
        return UNASSIGNED
    base = root.rsplit("/", 1)[-1]
    original = str(session.get("radice") or session.get("cartella")).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    for name in config["progetti"]:
        if name.lower() == base.lower():
            return name
    return original or UNASSIGNED


def is_generic(path: str) -> bool:
    """Cartella utente, temporanea o disco intero: non dicono nulla sulla commessa."""
    home = normalize_path(str(Path.home()))
    temporary = normalize_path(tempfile.gettempdir())
    if path in (home, temporary) or path.startswith(temporary + "/"):
        return True
    parts = [part for part in path.split("/") if part]
    if len(parts) <= 1:
        return True
    if len(parts) <= 3 and parts[-2].lower() in ("users", "home"):
        return True
    return parts[-1].lower() in ("desktop", "documents", "documenti", "downloads", "onedrive", "dropbox") and len(parts) <= 4


# --- Attività dagli indizi ----------------------------------------------------


def _pretty(text: str) -> str:
    known = NAMES.get(text.lower())
    if known:
        return known
    spaced = re.sub(r"(?<=[a-zà-ù])(?=[A-Z])", " ", text)
    words = re.sub(r"[-_.]+", " ", spaced).split()
    if not words:
        return ""
    name = " ".join(words)
    return (name[0].upper() + name[1:])[:60]


def _area_of_file(name: str, root: str) -> str:
    path = normalize_path(name)
    base = normalize_path(root)
    original = str(name).replace("\\", "/")
    if base and path.startswith(base + "/"):
        relative = original[len(original) - (len(path) - len(base) - 1) :]
    elif original.startswith("/") or (len(original) > 1 and original[1] == ":"):
        # Fuori dalla commessa: file temporanei o di un altro progetto.
        return ""
    else:
        relative = original
    parts = [part for part in relative.split("/") if part and part != "."]
    if not parts:
        return ""
    if parts[0].startswith("."):
        return "Configurazione"
    while len(parts) > 1 and parts[0].lower() in CONTAINERS:
        parts.pop(0)
    if len(parts) > 1:
        return _pretty(parts[0])
    stem = parts[0].rsplit(".", 1)[0] if "." in parts[0][1:] else parts[0]
    stem = re.sub(r"^test[_-]|[_-]test$", "", stem, flags=re.I)
    return "" if stem.lower() in CONTAINERS or stem.lower() in ("index", "__init__", "style", "styles") else _pretty(stem)


def _area_of_branch(branch: str) -> str:
    text = (branch or "").strip()
    if text.lower() in MAIN_BRANCHES:
        return ""
    last = text.rsplit("/", 1)[-1]
    # Rami creati da soli dagli strumenti: un codice non è il nome di un'attività.
    if not re.search(r"[a-zA-Z]{3}", last) or re.fullmatch(r"[0-9a-f-]{7,}", last):
        return ""
    return _pretty(last)


def area_of_turn(hints: dict, root: str) -> str:
    branch = _area_of_branch(hints.get("r", ""))
    if branch:
        return branch
    for match in ISSUE.finditer(hints.get("t", "")):
        code = match.group(0)
        if not STANDARDS.match(code):
            return f"Richiesta {code}"
    areas = Counter(filter(None, (_area_of_file(name, root) for name in hints.get("f") or [])))
    specific = Counter({name: count for name, count in areas.items() if name not in ("Configurazione", "Documentazione")})
    chosen = specific or areas
    return chosen.most_common(1)[0][0] if chosen else ""


def infer(session: dict) -> list:
    """Attività di ogni turno secondo gli indizi. Chi non ne ha segue il turno vicino."""
    root = session.get("radice") or session.get("cartella") or ""
    areas = [area_of_turn(hints_of(turn), root) for turn in session["turni"]]
    previous = ""
    for index, area in enumerate(areas):
        if area:
            previous = area
        else:
            areas[index] = previous
    following = ""
    for index in range(len(areas) - 1, -1, -1):
        if areas[index]:
            following = areas[index]
        else:
            areas[index] = following
    title = session.get("titolo") or ""
    return [area or title or GENERIC for area in areas]


def hints_of(turn: list) -> dict:
    return turn[5] if len(turn) > 5 else {}


# --- Attribuzione finale ------------------------------------------------------


def follow_alias(entries: dict, project: str, activity: str) -> tuple:
    """Applica le attività rinominate, unite o spostate."""
    for _step in range(6):
        rule = (entries["alias"].get(project) or {}).get(activity.lower())
        if not rule:
            break
        project = rule.get("c") or project
        activity = rule["a"]
    return project, activity


def attribute(session_id: str, session: dict, config: dict, entries: dict) -> list:
    """Per ogni turno: (commessa, attività, origine)."""
    base = project_of(session_id, session, config, entries["sessioni"])
    chosen = (entries["sessioni"].get(session_id) or {}).get("attivita")
    labels = entries["attribuzioni"].get(session_id) or {}
    inferred = infer(session)
    result = []
    for index, turn in enumerate(session["turni"]):
        label = labels.get(str(turn[0])) or {}
        project = base
        if base == UNASSIGNED and label.get("c"):
            project = label["c"]
        if label.get("o") == USER:
            activity, origin = label["a"], USER
        elif chosen:
            activity, origin = chosen, USER
        elif label:
            activity, origin = label["a"], AUTO
        else:
            activity, origin = inferred[index], "indizi"
        project, activity = follow_alias(entries, project, activity)
        result.append((project, activity, origin))
    return result
