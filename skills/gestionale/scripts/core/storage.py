"""Dati su disco: impostazioni, sessioni raccolte, voci inserite a mano."""

from __future__ import annotations

import contextlib
import copy
import json
import os
import shutil
import time
from pathlib import Path

from .i18n import t

DEFAULT_CONFIG = {
    # Vuota: quella del computer.
    "lingua": "",
    "studio": "",
    "recapiti": "",
    "logo": "",
    "colore": "#0f5c6e",
    # Lavoro in gruppo: come ti vedono i colleghi, e la cartella che avete in comune.
    "persona": "",
    "cartella_comune": "",
    "criterio": "ore",
    "tariffa": 0.0,
    "valuta": "€",
    "pausa_max_min": 15,
    "presidio_max_min": 10,
    "margine_min": 2,
    "arrotonda_min": 15,
    "abbonamenti_mensili": 0.0,
    "addebita_ia": True,
    # Costi del computer. Con prezzo e potenza a zero si contano solo le ore d'uso.
    "pc_prezzo": 0.0,
    "pc_ore_vita": 10_000,
    "pc_watt": 0.0,
    "prezzo_energia": 0.0,
    "regime": "nessuno",
    # Vuoto: IVA, nella lingua in uso.
    "nome_imposta": "",
    "cassa": "nessuna",
    "aliquota_cassa": 0.04,
    "aliquota_iva": 0.22,
    "aliquota_ritenuta": 0.20,
    "ritenuta": True,
    "nota_ia": False,
    "analisi": True,
    "analisi_con": "",
    # Vuoto: il più leggero di ciascun programma.
    "modello_analisi": "",
    "token_al_mese": 50_000,
    # Chiede a Claude Code quanto del piano è usato: non costa token.
    "limiti": True,
    "saluto": True,
    "progetti": {},
}

DEFAULT_PROJECT = {
    "cliente": "",
    "stato": "in corso",
    "scadenza": "",
    "criterio": None,
    "tariffa": None,
    "prezzo": None,
    "ore_previste": None,
    "revisioni_incluse": None,
    "interno": False,
    "ritenuta": None,
    "cartelle": [],
    "parole": [],
    "studio": None,
    "recapiti": None,
    "logo": None,
    "lingua": None,
    # Vero, oppure il nome con cui la commessa è nota agli altri.
    "condivisa": None,
    "cartella_comune": None,
    # Il preventivo è tuo? Vuoto: lo è se qui ci sono prezzo, ore previste o consegne con un valore.
    "capofila": None,
    # Tariffa delle singole persone, se diversa da quella della commessa: {nome: importo}
    "tariffe": {},
}

# Valori della commessa che, se mancano, si prendono dalle impostazioni generali.
INHERITED = ("criterio", "tariffa", "ritenuta", "studio", "recapiti", "logo", "lingua", "cartella_comune")

DEFAULT_ENTRIES = {
    "prossimo_id": 1,
    "ore": [],
    "spese": [],
    "revisioni": [],
    "fatture": [],
    "incassi": [],
    "descrizioni": {},
    "descrizioni_auto": {},
    "sessioni": {},
    "prodotti": {},
    # Attività riconosciuta per singola richiesta: {sessione: {inizio: {"a": nome, "c": commessa, "o": origine}}}
    "attribuzioni": {},
    # Nome dato una volta sola a ogni pezzo di lavoro: {commessa: {indizio: {"a": nome, "c": commessa, "i": interno}}}
    "nomi": {},
    # Attività rinominate, unite o spostate: {commessa: {nome: {"a": nuovo nome, "c": nuova commessa}}}
    "alias": {},
    "proposte": [],
}

STORE_VERSION = 4

DEFAULT_SESSIONS = {
    "versione": 1,
    "sessioni": {},
    "file": {},
    "ultima_raccolta": None,
}


class GestionaleError(Exception):
    """Errore da mostrare all'utente senza traccia tecnica."""


def data_dir() -> Path:
    custom = os.environ.get("GESTIONALE_HOME")
    if custom:
        return Path(custom).expanduser()
    folder = Path.home() / ".gestionale"
    if not folder.exists():
        _bring_old_data(folder)
    return folder


def _bring_old_data(folder: Path) -> None:
    """Le prime versioni avevano altri nomi: i dati vengono copiati, non spostati."""
    for name in (".capocommessa", ".contaore"):
        old = Path.home() / name
        if old.is_dir():
            with contextlib.suppress(OSError):
                shutil.copytree(old, folder, ignore=shutil.ignore_patterns("*.lock", "*.tmp", "programma"))
            return


def _read_json(path: Path, default: dict) -> dict:
    base = copy.deepcopy(default)
    if not path.exists():
        return base
    try:
        with path.open(encoding="utf-8") as handle:
            stored = json.load(handle)
    except (OSError, ValueError) as error:
        raise GestionaleError(
            t("Cannot read {path} ({error}). If it is damaged, the previous copy is {name}.bak in the same folder.", path=path, error=error, name=path.name)
        ) from error
    base.update(stored)
    return base


def _write_json(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(content, handle, ensure_ascii=False, indent=1)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    os.replace(temporary, path)


def read_state(name: str) -> dict:
    """Piccoli promemoria interni: se si perdono si riparte da zero."""
    try:
        return json.loads((data_dir() / "stato" / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_state(name: str, content: dict) -> None:
    path = data_dir() / "stato" / f"{name}.json"
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)


@contextlib.contextmanager
def locked(wait_seconds: float = 10.0):
    """Evita che due sessioni scrivano insieme lo stesso registro."""
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder / "registro.lock"
    deadline = time.time() + wait_seconds
    while True:
        try:
            handle = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(handle)
            break
        except (FileExistsError, PermissionError):
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 300:
                    lock.unlink()
                    continue
            if time.time() > deadline:
                raise GestionaleError(t("The register is in use by another session: try again shortly."))
            time.sleep(0.1)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def load_config() -> dict:
    config = _read_json(data_dir() / "impostazioni.json", DEFAULT_CONFIG)
    for settings in config["progetti"].values():
        # Nomi della versione 0.1.0.
        if "prezzo_corpo" in settings:
            fixed = settings.pop("prezzo_corpo")
            if fixed is not None:
                settings.setdefault("prezzo", fixed)
                settings.setdefault("criterio", "prodotto")
        if settings.pop("concluso", False):
            settings.setdefault("stato", "conclusa")
        settings.pop("ore_tradizionali", None)
    return config


def save_config(config: dict) -> None:
    _write_json(data_dir() / "impostazioni.json", config)


def load_entries() -> dict:
    return _read_json(data_dir() / "voci.json", DEFAULT_ENTRIES)


def save_entries(entries: dict) -> None:
    _write_json(data_dir() / "voci.json", entries)


def load_sessions() -> dict:
    return _read_json(data_dir() / "sessioni.json", DEFAULT_SESSIONS)


def save_sessions(sessions: dict) -> None:
    _write_json(data_dir() / "sessioni.json", sessions)


def project_settings(config: dict, name: str) -> dict:
    settings = copy.deepcopy(DEFAULT_PROJECT)
    settings.update(config["progetti"].get(name, {}))
    for key in INHERITED:
        if settings[key] is None:
            settings[key] = config[key]
    return settings


def next_id(entries: dict) -> int:
    value = entries["prossimo_id"]
    entries["prossimo_id"] = value + 1
    return value
