"""Le prove del lavoro: cosa c'è nelle cartelle di una commessa e cosa è cambiato.

Serve all'assistente per capire che cosa è stato prodotto, in qualsiasi mestiere.
Raccoglie fatti: il giudizio sul loro valore resta a chi legge.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
from collections import OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import adapters, attribution
from . import hours as hr
from .adapters.base import normalize_path, shorten

CATEGORIES = OrderedDict(
    [
        ("Codice", "py js mjs ts tsx jsx html css scss java cs cpp cc c h go rs php rb sql r m vb bas cls ps1 sh ipynb swift kt dart lua gd gh ghx"),
        ("Documenti", "docx doc odt pdf md txt rtf tex pages epub"),
        ("Fogli di calcolo", "xlsx xls xlsm ods csv numbers"),
        ("Presentazioni", "pptx ppt odp key"),
        ("Disegni e modelli", "dwg dxf ifc rvt rfa skp 3dm step stp iges stl obj fbx blend mcb mgt s2k sdb nwd gltf glb 3mf f3d sldprt sldasm"),
        ("Grafica e immagini", "psd ai indd svg png jpg jpeg webp tif tiff gif fig xd afdesign"),
        ("Audio e video", "mp4 mov avi mkv wav mp3 aep prproj drp"),
        ("Dati e configurazione", "json yaml yml toml xml parquet db sqlite ini"),
    ]
)
BY_EXTENSION = {ext: name for name, text in CATEGORIES.items() for ext in text.split()}
SKIP_FOLDERS = {
    ".git", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build", "target",
    ".idea", ".vscode", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".next", "site-packages",
}  # fmt: skip
MAX_FILES = 20_000
MAX_TEXT = 1_000_000


def project_folders(project: str, store: dict, config: dict, entries: dict) -> list:
    """Cartelle della commessa che esistono su questo computer, senza doppioni."""
    found = OrderedDict()
    for folder in (config["progetti"].get(project) or {}).get("cartelle") or []:
        found[normalize_path(folder)] = folder
    for session_id, session in store["sessioni"].items():
        root = session.get("radice") or session.get("cartella")
        if not root or attribution.is_generic(normalize_path(root)):
            continue
        if attribution.project_of(session_id, session, config, entries["sessioni"]) == project:
            found.setdefault(normalize_path(root), root)
    folders = []
    for key in sorted(found, key=len):
        if any(key == known or key.startswith(known + "/") for known in (normalize_path(str(item)) for item in folders)):
            continue
        path = Path(found[key])
        if path.is_dir():
            folders.append(path)
    return folders


def _git(folder: Path, *arguments: str) -> str | None:
    command = ["git", "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", "-C", str(folder), *arguments]
    try:
        result = subprocess.run(command, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", errors="replace")


def list_files(folder: Path) -> tuple:
    """File della cartella: con git rispetta le esclusioni, altrimenti salta quelle di servizio."""
    tracked = _git(folder, "ls-files", "-co", "--exclude-standard", "-z")
    if tracked is not None:
        names = [name for name in tracked.split("\0") if name]
        return [folder / name for name in names[:MAX_FILES]], len(names) > MAX_FILES
    files = []
    for current, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if name not in SKIP_FOLDERS and not name.startswith(".")]
        for name in names:
            files.append(Path(current) / name)
            if len(files) >= MAX_FILES:
                return files, True
    return files, False


def commits(folder: Path, start: date | None, end: date | None) -> list:
    arguments = ["log", "--no-merges", "--date=short", "--pretty=format:%x1e%h%x1f%ad%x1f%s", "--shortstat"]
    if start:
        arguments.append(f"--since={start.isoformat()} 00:00:00")
    if end:
        arguments.append(f"--until={(end + timedelta(days=1)).isoformat()} 00:00:00")
    output = _git(folder, *arguments)
    found = []
    for block in (output or "").split("\x1e")[1:]:
        head, _separator, tail = block.partition("\n")
        parts = head.split("\x1f")
        if len(parts) != 3:
            continue
        files = re.search(r"(\d+) files? changed", tail)
        found.append({"codice": parts[0], "data": parts[1], "testo": parts[2], "file": int(files.group(1)) if files else 0})
    return found


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_TEXT:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _is_test(relative: Path) -> bool:
    name = relative.name.lower()
    return any(part.lower() in ("test", "tests", "collaudo") for part in relative.parts[:-1]) or name.startswith("test_")


def _what_it_does(path: Path, text: str) -> str:
    """Prima frase utile: docstring, commento iniziale o titolo."""
    if path.suffix == ".py":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            return ""
        summary = (ast.get_docstring(tree) or "").strip().split("\n")[0]
        names = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name[0] != "_"]
        if names:
            summary = f"{summary} [{', '.join(names[:8])}{'…' if len(names) > 8 else ''}]".strip()
        return shorten(summary, 220)
    match = re.search(r"<title>(.*?)</title>", text, re.I | re.S)
    if match:
        return shorten(match.group(1), 160)
    match = re.search(r"^\s*(?://|#|/\*\*?|--|;)\s*(.+)$", text[:1500], re.M)
    return shorten(match.group(1).strip("*/ "), 160) if match else ""


def describe_folder(folder: Path, start: date | None, end: date | None) -> dict:
    files, truncated = list_files(folder)
    counts = OrderedDict()
    lines = 0
    tests = 0
    modules = []
    notable = []
    recent = []
    for path in files:
        relative = path.relative_to(folder)
        category = BY_EXTENSION.get(path.suffix.lower().lstrip("."), "Altro")
        counts[category] = counts.get(category, 0) + 1
        is_test = _is_test(relative)
        tests += is_test
        try:
            status = path.stat()
        except OSError:
            continue
        changed = datetime.fromtimestamp(status.st_mtime).date()
        if (start is None or changed >= start) and (end is None or changed <= end):
            recent.append((changed.isoformat(), str(relative)))
        if category == "Codice" and not is_test:
            text = _read(path)
            size = sum(1 for line in text.splitlines() if line.strip())
            lines += size
            modules.append((size, str(relative), path, text))
        elif category not in ("Codice", "Dati e configurazione", "Altro", "Grafica e immagini"):
            notable.append((changed.isoformat(), str(relative), status.st_size))
    modules.sort(key=lambda item: -item[0])
    notable.sort(reverse=True)
    recent.sort(reverse=True)
    readme = ""
    for path in files:
        if path.parent == folder and path.name.lower().startswith(("readme", "leggimi")):
            readme = _read(path).strip()[:1500]
            break
    return {
        "cartella": str(folder),
        "presentazione": readme,
        "file": dict(sorted(counts.items(), key=lambda item: -item[1])),
        "elenco_parziale": truncated,
        "righe_di_codice": lines,
        "file_di_collaudo": tests,
        "moduli": [
            {"file": name, "righe": size, "cosa_fa": _what_it_does(path, text)} for size, name, path, text in modules[:15]
        ],
        "documenti": [{"file": name, "modificato": day, "kb": round(size / 1024)} for day, name, size in notable[:30]],
        "versioni": commits(folder, start, end),
        "file_recenti": [{"file": name, "modificato": day} for day, name in recent[:30]],
    }


def requests_of(project: str, store: dict, config: dict, entries: dict, start: date | None, end: date | None) -> list:
    """Richieste fatte all'IA, rilette al momento dai registri ancora presenti sul disco."""
    sources = {}
    for session_id, session in store["sessioni"].items():
        if session.get("registro") and attribution.project_of(session_id, session, config, entries["sessioni"]) == project:
            sources.setdefault(session["registro"], set()).add(session_id)
    readers = {adapter.NAME: adapter for adapter in adapters.load_all()}
    found = {}
    for source, session_ids in sources.items():
        path = Path(source)
        reader = readers.get(store["sessioni"][next(iter(session_ids))]["strumento"])
        if reader is None or not path.exists():
            continue
        for session in reader.read_file(path):
            if session.id not in session_ids:
                continue
            for moment, text in session.requests:
                day = hr.local_day(moment)
                if (start and day < start) or (end and day > end):
                    continue
                found[moment] = {"data": day.isoformat(), "testo": shorten(text, 300)}
    return [found[moment] for moment in sorted(found)]
