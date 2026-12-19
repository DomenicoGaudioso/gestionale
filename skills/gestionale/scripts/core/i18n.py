"""Lingue: testi, numeri e date.

Nel codice i testi sono in inglese, dentro `t("...")`. Ogni altra lingua è un file in `languages/`:
aggiungerne una non richiede di toccare il codice. Un testo senza traduzione resta in inglese.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).with_name("languages")
FORMAT = "@"
SOURCE = "en"

_current = SOURCE
# Lingue aggiunte dall'utente, nella cartella dei dati.
_extra_folder: Path | None = None


# --- Cataloghi ----------------------------------------------------------------


def add_folder(folder: Path) -> None:
    global _extra_folder
    if folder != _extra_folder:
        _extra_folder = folder
        catalog.cache_clear()


@lru_cache(maxsize=None)
def catalog(code: str) -> dict:
    """I testi di una lingua. Quelli aggiunti dall'utente prevalgono su quelli del programma."""
    texts = {}
    for folder in (FOLDER, _extra_folder):
        path = folder / f"{code}.json" if folder else None
        if path and path.exists():
            try:
                stored = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            texts.update({key: value for key, value in stored.items() if value})
    return texts


def codes() -> list:
    found = {path.stem for path in FOLDER.glob("*.json")}
    if _extra_folder and _extra_folder.is_dir():
        found |= {path.stem for path in _extra_folder.glob("*.json")}
    return sorted(found)


def name_of(code: str) -> str:
    return (catalog(code).get(FORMAT) or {}).get("name") or code


def supported(text: str) -> str:
    """Codice disponibile per «it», «it-IT», «it_IT.UTF-8» o «Italiano». Vuoto se non c'è."""
    value = text.strip().split(".")[0].replace("_", "-").lower()
    available = codes()
    if value in available:
        return value
    if value.split("-")[0] in available:
        return value.split("-")[0]
    return next((code for code in available if name_of(code).lower() == text.strip().lower()), "")


def use(code: str) -> None:
    global _current
    _current = supported(code or "") or SOURCE


def current() -> str:
    return _current


@contextmanager
def using(code: str | None):
    """Cambia lingua per un documento, per esempio per un cliente straniero."""
    global _current
    previous = _current
    if code:
        use(code)
    try:
        yield
    finally:
        _current = previous


# --- Testi --------------------------------------------------------------------


def t(text: str, /, **values) -> str:
    """Testo nella lingua in uso. I valori vanno fra graffe: t("{n} hours", n=3)."""
    translated = catalog(_current).get(text) or text
    return translated.format(**values) if values else translated


def plural(one: str, many: str, count, /, **values) -> str:
    return t(one if count == 1 else many, n=count, **values)


def is_word(word: str, text: str) -> bool:
    """Vero se il testo è quella parola in una qualsiasi delle lingue disponibili."""
    value = text.strip().lower()
    return value == word or any(value == catalog(code).get(word, "").lower() for code in codes())


# --- Numeri e date --------------------------------------------------------------


def _format(key: str) -> str:
    return (catalog(_current).get(FORMAT) or {}).get(key) or catalog(SOURCE)[FORMAT][key]


def locale_tag() -> str:
    return _format("locale") if _current in codes() and catalog(_current).get(FORMAT, {}).get("locale") else _current


def number(value: float, decimals: int = 2) -> str:
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\u0001").replace(".", _format("decimal")).replace("\u0001", _format("group"))


def quantity(value: float) -> str:
    return f"{value:g}".replace(".", _format("decimal"))


def compact(value: float) -> str:
    """Numeri grandi in breve: 48,2 M, 610 k."""
    if value >= 999_500:
        return f"{number(value / 1e6, 1 if value < 99_950_000 else 0)} M"
    return f"{number(value / 1e3, 0)} k" if value >= 1000 else number(value, 0)


def money(value: float, currency: str) -> str:
    amount = number(value)
    if currency == "R$":
        return f"R$ {amount}"
    if _format("currency") == "after":
        return f"{amount} {currency}"
    sign = "-" if value < 0 else ""
    space = " " if currency[-1:].isalpha() else ""
    return f"{sign}{currency}{space}{amount.lstrip('-')}"


def show_date(value: date | None) -> str:
    return value.strftime(_format("date")) if value else "—"


def show_day(value: date) -> str:
    """Giorno e mese, senza anno."""
    return value.strftime(_format("day"))


def show_moment(value: datetime) -> str:
    return f"{show_date(value)} {value:%H:%M}"


def csv_style() -> tuple:
    """Separatore, e se scrivere le date in forma ISO: Excel apre così il file senza domande."""
    comma = _format("decimal") == ","
    return (";" if comma else ","), not comma


def parse_date(text: str) -> date | None:
    value = text.strip().lower()
    if is_word("today", value):
        return date.today()
    if is_word("yesterday", value):
        return date.today() - timedelta(days=1)
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    match = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})", value)
    if match:
        first, second, year = (int(part) for part in match.groups())
        year += 2000 if year < 100 else 0
        if _current == SOURCE and first <= 12 and second <= 12 and first != second:
            # In inglese 3/4 è il 3 aprile o il 4 marzo, a seconda del paese: meglio chiedere.
            return None
        if first <= 12 < second:
            first, second = second, first
        try:
            return date(year, second, first)
        except ValueError:
            return None
    for pattern in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


def parse_number(text: str) -> float | None:
    """Accetta 1.234,56 - 1,234.56 - 1234.56 - 1234,56, con o senza valuta."""
    value = re.sub(r"[\s\u00a0\u202f']", "", text)
    value = re.sub(r"^[^\d+-]+|[^\d]+$", "", value)
    marks = [mark for mark in value if mark in ".,"]
    if len(set(marks)) == 2:
        decimal = marks[-1]
        value = value.replace("," if decimal == "." else ".", "").replace(decimal, ".")
    elif len(marks) > 1:
        value = value.replace(marks[0], "")
    elif marks:
        thousands = re.fullmatch(r"[+-]?\d{1,3}[.,]\d{3}", value) and marks[0] == _format("group")
        value = value.replace(marks[0], "" if thousands else ".")
    try:
        return float(value)
    except ValueError:
        return None


def parse_bool(text: str) -> bool | None:
    value = text.strip().lower()
    if value in ("true", "1", "y", "s", "si", "o", "j", "on", "vero") or is_word("yes", value):
        return True
    if value in ("false", "0", "n", "off", "falso") or is_word("no", value):
        return False
    return None


# --- Lingua del computer ----------------------------------------------------------


def detect() -> str:
    """Codice della lingua del sistema, o vuoto se non si riesce a sapere."""
    found = ""
    if os.name == "nt":
        found = _windows_language()
    elif sys.platform == "darwin":
        found = _mac_language()
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name) or ""
        if not found and value.split(".")[0] not in ("", "C", "POSIX"):
            found = value
    if not found:
        return ""
    return supported(found) or SOURCE


def _windows_language() -> str:
    try:
        import ctypes
        import locale

        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except Exception:  # senza questa informazione si passa alle variabili d'ambiente
        return ""


def _mac_language() -> str:
    try:
        command = ["defaults", "read", "-g", "AppleLanguages"]
        output = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    match = re.search(r'"?([a-z]{2,3}(?:-[A-Za-z0-9]+)*)"?', output)
    return match.group(1) if match else ""


# --- Lingue nuove -------------------------------------------------------------------


def template() -> dict:
    """Tutto ciò che vede l'utente, pronto da tradurre."""
    texts = dict(catalog(SOURCE))
    texts[FORMAT] = {**texts[FORMAT], "name": "", "locale": ""}
    return texts


def check(texts: dict) -> tuple:
    """Testi utilizzabili, ed elenco di ciò che non va: mancanti o con segnaposto diversi."""
    reference = catalog(SOURCE)
    good = {}
    wrong = []
    for key, original in reference.items():
        value = texts.get(key)
        if key == FORMAT:
            good[key] = {**original, **value} if isinstance(value, dict) else dict(original)
            continue
        if not isinstance(value, str) or not value.strip():
            wrong.append(key)
        elif placeholders(value) != placeholders(original):
            wrong.append(key)
        else:
            good[key] = value
    return good, wrong


def placeholders(text: str) -> set:
    return set(re.findall(r"\{(\w+)\}", text))
