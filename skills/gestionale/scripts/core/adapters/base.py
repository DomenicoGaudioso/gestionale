"""Parti comuni a tutti gli adattatori.

Ogni adattatore traduce i registri del suo strumento in una lista di eventi:

    (istante_ms, tipo, testo, token)
    (istante_ms, tipo, testo, token, {"scritti": [...], "letti": [...], "ramo": "..."})

I token sono tre numeri, [nuovi, riletti, scritti]: ciò che l'IA ha letto per la prima volta, ciò che
ha riletto dalla memoria della conversazione e ciò che ha scritto. Zero se lo strumento non li dice.

Il quinto elemento è facoltativo: dice quali file sono stati toccati e su quale ramo,
e serve a riconoscere da sole le attività. Il tipo è uno di:
    HUMAN     una richiesta scritta da una persona
    AUTOMATIC una richiesta partita da sola (script, agenti, attività pianificate)
    ACTIVITY  l'IA che lavora o risponde
    SPENDING  solo token, di un agente secondario: il suo tempo cade già nel turno principale
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HUMAN = "human"
AUTOMATIC = "automatic"
ACTIVITY = "activity"
SPENDING = "spending"

MINUTE = 60_000
# Pausa oltre la quale l'IA non stava lavorando (attesa di un permesso, PC sospeso).
MACHINE_GAP = 10 * MINUTE


@dataclass
class Session:
    id: str
    tool: str
    cwd: str = ""
    title: str = ""
    first_prompt: str = ""
    turns: list = field(default_factory=list)
    # Richieste scritte dalla persona: servono a capire il lavoro e non vengono mai salvate.
    requests: list = field(default_factory=list)
    # Quanto del piano risultava usato, se lo strumento lo scrive: [minuti, percentuale, scadenza, letto].
    limits: list = field(default_factory=list)

    def to_dict(self) -> dict:
        record = {
            "strumento": self.tool,
            "cartella": self.cwd,
            "radice": project_root(self.cwd),
            "titolo": self.title,
            "prima_richiesta": self.first_prompt,
            "turni": self.turns,
        }
        if self.limits:
            record["limiti"] = self.limits
        return record


def to_ms(value) -> int | None:
    """Accetta ISO 8601, secondi o millisecondi dall'epoca."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value if value > 1e11 else value * 1000)
    text = str(value).strip().replace("Z", "+00:00")
    if "." in text:
        head, tail = text.split(".", 1)
        digits = ""
        for character in tail:
            if not character.isdigit():
                break
            digits += character
        zone = tail[len(digits):]
        text = f"{head}.{digits[:6].ljust(6, '0')}{zone}"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp() * 1000)


def read_jsonl(path: Path, skip_prefixes: tuple = ()):
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if skip_prefixes and line.startswith(skip_prefixes):
                continue
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                yield record


def shorten(text: str, limit: int = 90) -> str:
    flat = " ".join(str(text or "").split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"


def count(*amounts) -> list:
    """Token nuovi, riletti e scritti, con zero al posto di ciò che manca o non è un numero."""
    return [int(amount) if isinstance(amount, (int, float)) and amount > 0 else 0 for amount in amounts]


TEXT_LIMIT = 160
FILES_LIMIT = 8


def build_turns(events: list) -> list:
    """Raggruppa gli eventi in turni: [inizio, fine, ms di lavoro IA, token, umano, indizi].

    Gli indizi servono ad attribuire il turno: inizio del testo, file toccati, ramo.
    """
    turns = []
    current = None
    last = None
    early = [0, 0, 0]
    for moment, kind, text, tokens, *rest in sorted(events, key=lambda item: item[0]):
        if kind == SPENDING:
            _add_tokens(current[3] if current else early, tokens)
            continue
        starts_turn = kind == HUMAN or current is None
        if kind == AUTOMATIC and last is not None and moment - last > MINUTE:
            starts_turn = True
        if starts_turn:
            current = [moment, moment, 0, early, 1 if kind == HUMAN else 0, {}]
            early = [0, 0, 0]
            if text:
                current[5]["t"] = shorten(text, TEXT_LIMIT)
            turns.append(current)
        else:
            gap = moment - current[1]
            if gap <= MACHINE_GAP:
                current[2] += gap
            current[1] = moment
        _add_tokens(current[3], tokens)
        if rest and rest[0]:
            _add_hints(current[5], rest[0])
        last = moment
    for turn in turns:
        # I file letti contano solo se non ne è stato scritto nessuno.
        read = turn[5].pop("letti", [])
        if read and "f" not in turn[5]:
            turn[5]["f"] = read
        if not any(turn[3]):
            turn[3] = 0
    return turns


def _add_tokens(total: list, tokens) -> None:
    for index, amount in enumerate(tokens or ()):
        total[index] += amount


def _add_hints(hints: dict, extra: dict) -> None:
    for source, target in (("scritti", "f"), ("letti", "letti")):
        for name in extra.get(source) or []:
            files = hints.setdefault(target, [])
            if name and name not in files and len(files) < FILES_LIMIT:
                files.append(name)
    if extra.get("ramo") and "r" not in hints:
        hints["r"] = extra["ramo"]


def build_session(session_id: str, tool: str, cwd: str, title: str, events: list) -> Session | None:
    turns = build_turns(events)
    if not turns:
        return None
    first_prompt = ""
    for _moment, kind, text, *_rest in sorted(events, key=lambda item: item[0]):
        if kind == HUMAN and text:
            first_prompt = shorten(text)
            break
    return Session(
        id=session_id,
        tool=tool,
        cwd=cwd,
        title=shorten(title),
        first_prompt=first_prompt,
        turns=turns,
        requests=[(item[0], item[2]) for item in events if item[1] == HUMAN and item[2]],
    )


def normalize_path(path: str) -> str:
    """Percorso confrontabile: barre normali, minuscolo su Windows, senza barra finale."""
    text = str(path or "").replace("\\", "/")
    if text.startswith("//?/"):
        text = text[4:]
    if len(text) > 1 and text[1] == ":":
        text = text.lower()
    return text.rstrip("/")


def project_root(cwd: str) -> str:
    """Cartella del progetto: il repository git che contiene cwd, altrimenti cwd."""
    if not cwd:
        return ""
    text = str(cwd).replace("\\", "/")
    marker = "/.claude/worktrees/"
    if marker in text:
        return text.split(marker, 1)[0]
    folder = Path(cwd)
    home = normalize_path(str(Path.home()))
    try:
        for candidate in [folder, *folder.parents]:
            if normalize_path(str(candidate)) == home:
                break
            if (candidate / ".git").exists():
                return str(candidate)
    except OSError:
        pass
    return str(cwd)
