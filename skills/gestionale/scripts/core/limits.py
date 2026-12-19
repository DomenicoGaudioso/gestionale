"""Quanto del piano è già usato, come lo dicono gli strumenti stessi.

- Codex lo scrive nei suoi registri a ogni risposta.
- Claude Code lo dice con il comando /usage, che non interroga nessun modello e non costa token.
- Se non c'è altro modo, lo può dire l'utente.

Una lettura è [minuti della finestra, percentuale usata, quando riparte, quando è stata letta], in millisecondi.
"""

from __future__ import annotations

import re
import subprocess
import time
from datetime import datetime, timedelta

from . import analysis, storage

CLAUDE = "Claude Code"
WEEK = 7 * 24 * 60
DAY_MS = 86_400_000
KEPT = 30
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

# In sottofondo basta ogni tanto; quando si chiede, la lettura deve essere di adesso.
IN_BACKGROUND = 360
ON_REQUEST = 15


def _same_window(one: list, other: list) -> bool:
    """La scadenza può ballare di qualche minuto da una lettura all'altra."""
    return abs(one[0] - other[0]) <= 10 and abs(one[2] - other[2]) < one[0] * 60_000 / 4


def _one_per_window(found: list) -> list:
    """Di ogni finestra resta l'ultima lettura. Dalla finestra più vecchia."""
    kept = []
    for reading in sorted(found, key=lambda item: (item[2], item[3])):
        if kept and _same_window(kept[-1], reading):
            if reading[3] >= kept[-1][3]:
                kept[-1] = reading
        else:
            kept.append(reading)
    return kept


def readings(store: dict) -> dict:
    """Tutte le letture, per strumento."""
    found = {}
    for session in store["sessioni"].values():
        found.setdefault(session["strumento"], []).extend(session.get("limiti") or [])
    for tool, known in storage.read_state("limiti").items():
        found.setdefault(tool, []).extend(known)
    return {tool: _one_per_window(known) for tool, known in found.items() if known}


def save(tool: str, reading: list) -> None:
    state = storage.read_state("limiti")
    state[tool] = _one_per_window([*state.get(tool, []), reading])[-KEPT:]
    storage.write_state("limiti", state)


# --- Claude Code -----------------------------------------------------------------

USED = re.compile(r"^\W*Current week(?: \(all models\))?\s*:\s*(\d+(?:\.\d+)?)% used(.*)$", re.M | re.I)
RESETS = re.compile(
    r"resets\s+(?:([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,?\s+(\d{4}))?(?:,|\s+at)?\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)?", re.I
)


def parse_usage(text: str, now: datetime) -> list | None:
    """Da «Current week (all models): 62% used · resets Dec 23 at 10am (Europe/Rome)» a una lettura."""
    line = USED.search(text)
    when = RESETS.search(line.group(2)) if line else None
    if not when:
        return None
    month, day, year, hour, minute, half = when.groups()
    hour = int(hour) % 12 + (12 if half.lower() == "pm" else 0) if half else int(hour)
    try:
        # L'orario è quello del computer. Senza data è la prossima volta che arriva quell'ora.
        ends = now.replace(hour=hour, minute=int(minute or 0), second=0, microsecond=0)
        if month:
            ends = ends.replace(year=int(year or now.year), month=MONTHS.index(month.lower()) + 1, day=int(day))
            if not year and ends < now - timedelta(days=30):
                ends = ends.replace(year=now.year + 1)
        elif ends <= now:
            ends += timedelta(days=1)
    except ValueError:
        return None
    return [WEEK, float(line.group(1)), int(ends.timestamp() * 1000), int(now.timestamp() * 1000)]


def refresh(store: dict, config: dict, minutes: int) -> None:
    """Chiede a Claude Code quanto del piano è usato, se l'ultima risposta è più vecchia di `minutes`."""
    now = time.time()
    state = storage.read_state("lettura_limiti")
    if not config["limiti"] or now - state.get("quando", 0) < minutes * 60 or now < state.get("sospesa", 0):
        return
    latest = max((session["turni"][-1][1] for session in store["sessioni"].values() if session["strumento"] == CLAUDE and session["turni"]), default=0)
    executable = analysis.find_program("claude") if now * 1000 - latest < 8 * DAY_MS else ""
    if not executable:
        return
    storage.write_state("lettura_limiti", {"quando": now})
    folder = storage.data_dir() / "analisi"
    folder.mkdir(parents=True, exist_ok=True)
    command = [executable, "-p", "/usage", "--model", "haiku", "--tools", "", "--output-format", "json"]
    light = ["--no-session-persistence", "--strict-mcp-config", "--safe-mode"]
    for attempt in ([*command, *light], command):
        try:
            result = subprocess.run(
                attempt, stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False, cwd=folder,
                env=analysis.clean_environment(), **analysis.hidden(),
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return
        text, tokens = analysis.read_output("claude", result.stdout.decode("utf-8", errors="replace"))
        if tokens:
            # Una versione che non conosce il comando lo ha passato al modello: per un mese non si riprova.
            analysis.record_spending(tokens)
            storage.write_state("lettura_limiti", {"quando": now, "sospesa": now + 30 * 86_400})
            return
        if text:
            reading = parse_usage(text, datetime.now())
            if reading:
                save(CLAUDE, reading)
            return
