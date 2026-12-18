"""Un adattatore per ogni strumento di IA.

Per aggiungerne uno basta un file in questa cartella con:

    NAME = "Nome dello strumento"

    def find_files() -> list[Path]:
        ...

    def read_file(path: Path) -> list[Session]:
        ...

Viene trovato da solo: non serve registrarlo da nessuna parte.
"""

from __future__ import annotations

import importlib
import pkgutil


def load_all() -> list:
    modules = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda item: item.name):
        if info.name.startswith("_") or info.name == "base":
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if hasattr(module, "NAME") and hasattr(module, "find_files"):
            modules.append(module)
    return modules
