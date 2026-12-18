"""Intestazione dei documenti: logo, nome, recapiti e colore di chi li emette."""

from __future__ import annotations

import base64
import re
from pathlib import Path

from .i18n import t
from .storage import GestionaleError, data_dir

MAX_LOGO = 2_000_000
TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "svg": "image/svg+xml"}


def _kind(content: bytes) -> str:
    """Il tipo si riconosce dal contenuto: l'estensione può essere sbagliata."""
    if content.startswith(b"\x89PNG\r\n"):
        return "png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    if b"<svg" in content[:4000].lower():
        return "svg"
    raise GestionaleError(t("The logo must be PNG, JPG, SVG, WebP or GIF."))


def save_logo(source: str, name: str) -> str:
    """Copia il logo fra i dati del gestionale e restituisce il nome del file."""
    path = Path(source).expanduser()
    if not path.is_file():
        raise GestionaleError(t("Cannot find the logo {path}.", path=path))
    content = path.read_bytes()
    if len(content) > MAX_LOGO:
        raise GestionaleError(t("The logo is over 2 MB: use a lighter version."))
    kind = _kind(content)
    folder = data_dir() / "loghi"
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w-]+", "_", name).strip("_") or "generale"
    for old in folder.glob(f"{slug}.*"):
        old.unlink()
    target = folder / f"{slug}.{kind}"
    target.write_bytes(content)
    return target.name


def logo_uri(filename: str) -> str:
    """Logo incorporato nella pagina, così il documento resta un solo file."""
    if not filename:
        return ""
    path = data_dir() / "loghi" / filename
    if not path.is_file():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{TYPES[path.suffix.lstrip('.')]};base64,{encoded}"


def parse_color(text: str) -> str:
    value = text.strip().lower()
    if re.fullmatch(r"#?[0-9a-f]{3}", value):
        value = "".join(character * 2 for character in value.lstrip("#"))
    if not re.fullmatch(r"#?[0-9a-f]{6}", value):
        raise GestionaleError(t("Invalid color: {text} (use for example #0f5c6e).", text=text))
    return "#" + value.lstrip("#")


def _channels(color: str) -> tuple:
    return tuple(int(color[index : index + 2], 16) for index in (1, 3, 5))


def _luminance(color: tuple) -> float:
    values = []
    for channel in color:
        share = channel / 255
        values.append(share / 12.92 if share <= 0.04045 else ((share + 0.055) / 1.055) ** 2.4)
    return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]


def contrast(first: tuple, second: tuple) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def readable(color: str, background: str, target: float = 4.5) -> str:
    """Schiarisce o scurisce il colore finché si legge bene sullo sfondo."""
    surface = _channels(background)
    original = _channels(color)
    goal = (0, 0, 0) if _luminance(surface) > 0.4 else (255, 255, 255)
    for step in range(0, 101):
        mixed = tuple(round(value + (end - value) * step / 100) for value, end in zip(original, goal))
        if contrast(mixed, surface) >= target:
            return "#{:02x}{:02x}{:02x}".format(*mixed)
    return "#{:02x}{:02x}{:02x}".format(*goal)
